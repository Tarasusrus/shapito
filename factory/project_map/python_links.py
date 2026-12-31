"""Resolve imports between tracked Python files. Nothing is executed, only the collected text is parsed."""

import ast
import os
import pkgutil
import posixpath
import sys
import warnings


def _standard_modules():
    names = getattr(sys, 'stdlib_module_names', None)
    if names is None:  # Python 3.9 has no such list
        library = os.path.dirname(os.__file__)
        found = pkgutil.iter_modules([library, os.path.join(library, 'lib-dynload')])
        names = {module.name for module in found} | set(sys.builtin_module_names)
    return frozenset(names)


_STANDARD = _standard_modules()


def _parse(content):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            return ast.parse(content)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def _imports(tree):
    """Yield the level, the module and the names after `from`; no names for a plain import."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield 0, alias.name, ()
        elif isinstance(node, ast.ImportFrom):
            yield node.level, node.module or '', [alias.name for alias in node.names]


def _file(base, module, paths):
    stem = posixpath.join(base, *module.encode().split(b'.')) if module else base
    package = posixpath.join(stem, b'__init__.py')
    if package in paths:
        return package
    return stem + b'.py' if module and stem + b'.py' in paths else None


def _targets(base, module, names, paths):
    found = _file(base, module, paths)
    inside = {name: _file(base, f'{module}.{name}' if module else name, paths) for name in names}
    result = {path for path in inside.values() if path}
    # `from package import part` needs the package itself only for what is not a file of its own.
    if found and (not names or not all(inside.values())):
        result.add(found)
    return result


def _ancestors(directory):
    while directory:
        yield directory
        directory = posixpath.dirname(directory)
    yield b''
    yield b'src'


def resolve_python_imports(contents):
    """Take raw paths with contents, return pairs of raw paths and the paths that cannot be parsed."""
    links, broken = set(), []
    for path, content in contents.items():
        tree = _parse(content)
        if tree is None:
            broken.append(path)
            continue
        here = posixpath.dirname(path)
        for level, module, names in _imports(tree):
            if level:
                base = here
                for _ in range(level - 1):
                    base = posixpath.dirname(base)
                targets = _targets(base, module, names, contents)
            elif module.split('.')[0] in _STANDARD:
                continue
            else:
                # The nearest folder upwards that has such a module: the search path is not known.
                targets = next(filter(None, (_targets(base, module, names, contents)
                                             for base in _ancestors(here))), ())
            links.update((path, target) for target in targets if target != path)
    return sorted(links), sorted(broken)
