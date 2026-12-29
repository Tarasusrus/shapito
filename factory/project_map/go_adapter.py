"""Resolve local Go imports using only collected files and parser facts."""

from collections import defaultdict
import posixpath

from . import go_worker
from .go_stdlib import STANDARD_IMPORTS


def _module_root(directory, modules):
    while directory not in modules:
        if not directory:
            return None
        directory = posixpath.dirname(directory)
    return directory


def _dependencies_allow_target(import_path, target_directory, root, requirements, replacements):
    unresolved = {(name, version) for name, version in requirements
                  if import_path == name or import_path.startswith(name + '/')}
    # Check all declared versions because the selected dependency version is unknown.
    for name, version, destination in replacements:
        if import_path != name and not import_path.startswith(name + '/'):
            continue
        if destination is None:
            return False
        suffix = import_path[len(name):].lstrip('/').encode('utf-8')
        directory = posixpath.normpath(posixpath.join(root, destination, suffix))
        if directory != (target_directory or b'.'):
            return False
        if version is None:
            unresolved = {requirement for requirement in unresolved if requirement[0] != name}
        else:
            unresolved.discard((name, version))
    return not unresolved


def _import_path(directory, root, module):
    if not module or directory == root:
        return module
    suffix = directory[len(root) + bool(root):]
    try:
        return module + '/' + suffix.decode('utf-8')
    except UnicodeDecodeError:
        return None


def _workspace_uses_only_module(directory, uses, root):
    if len(uses) != 1:
        return False
    path = uses[0]
    if not path or posixpath.isabs(path) or b'..' in path.split(b'/'):
        return False
    return posixpath.normpath(posixpath.join(directory, path)) == (root or b'.')


def _parsed_replacements(row):
    return [(item['Path'], item['Version'] or None,
             item['Destination'].encode('utf-8') if item['Local']
             and not posixpath.isabs(item['Destination']) else None)
            for item in row['Replacements']]


def _go_configuration(facts, unavailable, configuration):
    modules = {}
    workspaces = {}
    vendor_packages = {}
    unreadable = set(unavailable)
    inputs = {fact['rawRelativePath']: fact['content'] for fact in facts}
    inputs.update(dict.fromkeys(unreadable))
    for path, content in inputs.items():
        directory, name = posixpath.split(path)
        if name not in (b'go.mod', b'go.work', b'modules.txt'):
            continue
        row = None if path in unreadable else configuration.get(path)
        valid = row is not None and row['Status'] == 'ok'
        if name == b'go.mod':
            if valid:
                modules[directory] = (row['Module'], [(item['Path'], item['Version'])
                                                      for item in row['Requirements']],
                                      _parsed_replacements(row))
            else:
                modules[directory] = None, (), ()
        elif name == b'go.work':
            if valid:
                workspaces[directory] = ([path.encode('utf-8') for path in row['Uses']],
                                         _parsed_replacements(row))
            elif path in unreadable or row is not None or content is not None:
                workspaces[directory] = None
            else:
                # A path-only entry without parser or read status cannot confirm
                # workspace membership for a cross-module edge.
                workspaces[directory] = (None, ())
        elif name == b'modules.txt' and posixpath.basename(directory) == b'vendor':
            vendor_packages[posixpath.dirname(directory)] = (
                None if content is None else {line.strip() for line in content.splitlines()
                                              if not line.startswith(b'#')}
            )
    return modules, workspaces, vendor_packages


def resolve_go_imports(collected_facts, results_by_raw_path, unavailable=(), *, issues=None,
                       configuration=None):
    modules, workspaces, vendor_packages = _go_configuration(collected_facts, unavailable,
                                                             configuration or {})
    vendor_sources = {posixpath.dirname(path) for path in results_by_raw_path.keys() | set(unavailable)
                      if path.endswith(b'.go') and b'vendor' in path.split(b'/')[:-1]}

    packages = defaultdict(lambda: defaultdict(list))
    roots = {}
    for path, row in results_by_raw_path.items():
        if row['Status'] != 'ok':
            continue
        directory = posixpath.dirname(path)
        root = _module_root(directory, modules)
        roots[path] = root
        if root is None or directory in vendor_sources or path.endswith(b'_test.go'):
            continue
        import_path = _import_path(directory, root, modules[root][0])
        if import_path is not None and import_path not in STANDARD_IMPORTS:
            packages[import_path][directory, row['Package']].append(path)

    targets = {name: next(iter(identities.items())) for name, identities in packages.items()
               if len(identities) == 1}
    links = set()
    for path, root in roots.items():
        workspace = _module_root(posixpath.dirname(path), workspaces)
        vendor_roots = {root or b''}
        workspace_config = None
        if workspace is not None:
            vendor_roots.add(workspace)
            workspace_config = workspaces[workspace]
        missing_vendor_manifest = any(vendor_root in vendor_packages
                                      and vendor_packages[vendor_root] is None
                                      for vendor_root in vendor_roots)
        requirements = modules[root][1] if root is not None else ()
        workspace_may_shadow = workspace is not None and (
            workspace_config is None
            or (workspace_config[0] is not None
                and not _workspace_uses_only_module(workspace, workspace_config[0], root))
        )
        uncertain = False
        for spec in results_by_raw_path[path]['Imports']:
            name = spec['Path']
            if name not in targets:
                continue
            (directory, _), files = targets[name]
            if not any(target != path for target in files):
                continue
            # Another workspace member can shadow a package inside the importing module.
            # Vendor evidence can conflict with a candidate even inside the same module.
            cross_module = roots[files[0]] != root
            import_bytes = name.encode('utf-8')
            missing_vendor_may_shadow = missing_vendor_manifest and (
                cross_module or any(name == dependency or name.startswith(dependency + '/')
                                    for dependency, _ in requirements)
            )
            if (workspace_may_shadow or (workspace is not None and cross_module)
                    or missing_vendor_may_shadow or any(
                posixpath.join(vendor_root, b'vendor', import_bytes) in vendor_sources
                or import_bytes in (vendor_packages.get(vendor_root) or ())
                for vendor_root in vendor_roots
            )):
                uncertain = True
                continue
            if workspace_config and not _dependencies_allow_target(
                name, directory, workspace, (), workspace_config[1]
            ):
                uncertain = True
                continue
            if root is not None:
                module, _, replacements = modules[root]
                if module is None or not _dependencies_allow_target(
                    name, directory, root, requirements if cross_module else (), replacements
                ):
                    uncertain = True
                    continue
            links.update((path, target) for target in files if target != path)
        if uncertain and issues is not None:
            issues.append(dict(path=path.decode('utf-8', errors='replace'), stage='resolve',
                               reason='go-import-configuration-uncertain'))
    return sorted(links)


def collect_go_results(worker, facts, shell_paths=()):
    sources = []
    auxiliary = []
    kinds = {b'go.mod': 'module', b'go.work': 'workspace'}
    for fact in facts:
        path = fact['rawRelativePath']
        if path.endswith(b'.go'):
            sources.append(fact)
        else:
            kind = kinds.get(posixpath.basename(path))
            if kind is None and path in shell_paths and worker is not None:
                kind = 'shell'
            if kind is not None:
                auxiliary.append((fact, kind))
    try:
        results = go_worker.parse_sources(worker, sources, auxiliary)
    except go_worker.WorkerFailure as error:
        failed = sources or [fact for fact, _ in auxiliary]
        return {}, {}, [dict(path=fact['relativePath'], stage='worker', reason=str(error))
                        for fact in failed]
    issues = []
    for fact, kind in [(fact, 'go-source') for fact in sources] + auxiliary:
        if results[fact['rawRelativePath']]['Status'] != 'ok':
            issues.append(dict(path=fact['relativePath'], stage='parse', reason=f'invalid-{kind}'))
    go_results = {fact['rawRelativePath']: results[fact['rawRelativePath']] for fact in sources}
    configuration = {fact['rawRelativePath']: results[fact['rawRelativePath']]
                     for fact, kind in auxiliary if kind != 'shell'}
    return go_results, configuration, issues
