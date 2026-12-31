"""Exercise the release layout using offline builds and disposable Git checkouts."""

from base64 import b64decode, b64encode
from contextlib import ExitStack
from html.parser import HTMLParser
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from urllib.parse import urlsplit

from test_project_map_http import MapHTTPTests
from test_project_map_trials import git


PROJECT = Path(__file__).resolve().parent.parent
FOLDER = 'arbitrary <button data-map-sentinel>confirm'
MODULE = f'{FOLDER}/nested/<input data-map-sentinel>.sh'
SOURCES = {'sdd-root-fixture.go': 'go', 'fixture-python/deep/source.py': 'python',
           MODULE: 'shell'}
TEST_SOURCE = 'fixture-only-tests/internal/source_test.go'
NEW_SOURCE = 'other folder 719/sub/added.py'

AUDIT = '''
import json
import os
import sys

def trace(event, args):
    if event == 'subprocess.Popen':
        record = [event, args[1]]
    elif event in ('os.system', 'os.exec', 'os.posix_spawn', 'socket.connect'):
        record = [event]
    else:
        return
    with open(os.environ['MAP_TEST_TRACE'], 'a', encoding='utf-8') as out:
        out.write(json.dumps(record, default=os.fspath) + '\\n')

with open(os.environ['MAP_TEST_TRACE'], 'a', encoding='utf-8') as out:
    out.write(json.dumps(['startup', sys.argv]) + '\\n')
sys.addaudithook(trace)
'''


class LaunchDocument(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tokens = []

    def handle_starttag(self, tag, attrs):
        self.tokens.append(['start', tag, dict(attrs)])

    def handle_endtag(self, tag):
        self.tokens.append(['end', tag])

    def handle_data(self, data):
        self.tokens.append(['text', data])


class InstalledMapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workspace = Path(cls.enterClassContext(tempfile.TemporaryDirectory())).resolve()
        cls.source = cls.workspace / 'full SDD source'
        shutil.copytree(PROJECT, cls.source, ignore=shutil.ignore_patterns('.git', '__pycache__'))
        git(cls.source, 'init', '--quiet')
        for path in (*SOURCES, TEST_SOURCE):
            cls.write_source(cls.source, path)
        git(cls.source, 'add', '-A')
        git(cls.source, '-c', 'user.name=Map Fixture', '-c', 'user.email=map@example.invalid',
            'commit', '--quiet', '-m', 'SDD fixture revision')
        env = dict(os.environ, GOTOOLCHAIN='local', GOPROXY='off', GOSUMDB='off')
        release = cls.workspace / 'release'
        cls.build(['bash', 'tools/release.sh', 'map-fixture', str(release)], cls.source, env)
        cls.install = cls.workspace / 'home' / '.shapito' / 'app' / 'map-fixture'
        cls.install.mkdir(parents=True)
        archive, = release.glob('*.tar.gz')
        with tarfile.open(archive) as bundle:
            bundle.extractall(cls.install)
        if not (cls.install / 'bin' / 'shapito').is_file():
            raise AssertionError('Release does not ship the Shapito binary')
        env.update(GOOS='', GOARCH='')
        cls.build(['go', 'build', '-o', str(cls.install / 'bin' / 'shapito'), '.'],
                  cls.source / 'shapito', env)
        current = cls.install.with_name('current')
        current.symlink_to(cls.install, target_is_directory=True)
        cls.command = cls.workspace / 'home' / '.local' / 'bin' / 'shapito'
        cls.command.parent.mkdir(parents=True)
        cls.command.symlink_to(current / 'bin' / 'shapito')

    @staticmethod
    def build(command, cwd, env):
        run = subprocess.run(command, cwd=cwd, env=env, text=True, capture_output=True, timeout=150)
        if run.returncode:
            raise AssertionError(run.stdout + run.stderr)

    @staticmethod
    def write_source(root, path):
        source = root / path
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text('package fixture\n' if source.suffix == '.go' else '# map fixture\n',
                          encoding='utf-8')

    def setUp(self):
        self.scratch = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.workspace)))

    def clone(self, path):
        clone = self.scratch / path
        clone.parent.mkdir(parents=True, exist_ok=True)
        git(self.source, 'clone', '--quiet', '--no-local', str(self.source), str(clone))
        return clone

    def launch(self, directory, *, cli, worker=None):
        with ExitStack() as cleanup:
            run = Path(cleanup.enter_context(tempfile.TemporaryDirectory(dir=self.scratch)))
            home = run / 'home'
            home.mkdir()
            (run / 'sitecustomize.py').write_text(AUDIT, encoding='utf-8')
            trace = run / 'trace'
            output = run / 'output'
            command = ([str(self.command), 'map'] if cli else
                       [sys.executable, str(self.install / 'factory' / 'map_server.py'), '.'])
            if worker is not None:
                command += ['--go-worker', str(worker)]
            runtime_bin = run / 'bin'
            runtime_bin.mkdir()
            for tool in ('git', 'python3'):
                executable = shutil.which(tool)
                self.assertIsNotNone(executable, tool)
                (runtime_bin / tool).symlink_to(Path(executable).resolve())
                self.assertIsNotNone(shutil.which(tool, path=str(runtime_bin)))
            self.assertIsNone(shutil.which('go', path=str(runtime_bin)))
            env = dict(os.environ, HOME=str(home), PATH=str(runtime_bin),
                       PYTHONPATH=str(run), MAP_TEST_TRACE=str(trace))
            with output.open('wb') as stream:
                process = subprocess.Popen(command, cwd=directory, env=env, stdout=stream,
                                           stderr=subprocess.STDOUT, start_new_session=True)
            cleanup.callback(MapHTTPTests.stop, process)
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                text = output.read_text(encoding='utf-8')
                match = re.search(r'http://[^\s]+', text)
                if match or process.poll() is not None:
                    break
                time.sleep(0.02)
            self.assertIsNotNone(match, f'Installed map did not emit its loopback link:\n{text}')
            url = urlsplit(match[0])
            self.assertEqual((url.scheme, url.hostname, url.query), ('http', '127.0.0.1', ''))
            self.assertTrue(url.fragment)
            self.assertTrue(url.port)
            host = MapHTTPTests()
            host.origin, host.host, host.port = f'{url.scheme}://{url.netloc}', url.netloc, url.port
            host.secret, host.shell = url.fragment, url.path or '/'
            self.addCleanup(cleanup.pop_all().close)
            return host, match[0], trace

    def assert_snapshot(self, snapshot, root, fixture_sources):
        self.assertFalse(snapshot['stale'])
        folders = snapshot['folders']
        self.assertEqual(len({folder['folderKey'] for folder in folders}), len(folders))
        self.assertEqual(len({folder['label'] for folder in folders}), len(folders))
        seen = {}
        for folder in folders:
            self.assertTrue(folder['modules'])
            for module in folder['modules']:
                path = module['relativePath']
                self.assertFalse(Path(path).is_absolute())
                self.assertTrue((root / path).is_file(), path)
                self.assertNotIn(path, seen)
                self.assertEqual(folder['label'], path.split('/')[0] if '/' in path else '(корень)')
                seen[path] = module['language']
        for path, language in fixture_sources.items():
            self.assertEqual(seen.get(path), language)
        self.assertNotIn(TEST_SOURCE, seen)
        self.assertNotIn('untracked folder/source.py', seen)
        self.assertNotIn('fixture-only-tests', {folder['label'] for folder in folders})

    def test_installed_command_maps_both_clones_and_discovers_staged_folder(self):
        left = self.clone('left checkout')
        right = self.clone('nested location/right checkout')
        self.assertEqual(git(left, 'rev-parse', 'HEAD'), git(right, 'rev-parse', 'HEAD'))
        self.write_source(left, 'untracked folder/source.py')
        self.write_source(left, NEW_SOURCE)
        original_status = git(left, 'status', '--porcelain=v1', '--untracked-files=all')
        first, _, trace = self.launch(left, cli=True)
        second, _, _ = self.launch(right / 'fixture-python' / 'deep', cli=True)
        before = json.loads(first.assert_success(first.refresh()))
        identical = json.loads(second.assert_success(second.refresh()))
        self.assert_snapshot(before, left, SOURCES)
        self.assertEqual((before.pop('project'), identical.pop('project')), (left.name, right.name))
        self.assertEqual(before, identical)
        self.assertEqual(original_status, git(left, 'status', '--porcelain=v1', '--untracked-files=all'))
        self.assertNotIn(NEW_SOURCE.split('/')[0], {row['label'] for row in before['folders']})
        git(left, 'add', '--', NEW_SOURCE)
        after = json.loads(first.assert_success(first.refresh()))
        self.assert_snapshot(after, left, {**SOURCES, NEW_SOURCE: 'python'})
        self.assertEqual(after['testCount'], before['testCount'])
        expected_test_count = before['testCount']
        self.assertGreaterEqual(expected_test_count, 1)
        git(left, 'rm', '--cached', '--', TEST_SOURCE)
        self.assertEqual(json.loads(first.assert_success(first.refresh()))['testCount'],
                         expected_test_count - 1)
        self.assert_refresh_commands(trace, left, ['discovery', 'index', 'index', 'index'],
                             with_worker=True)

    def test_nested_install_serves_initial_and_updated_tracked_sources(self):
        root = self.scratch / 'selected checkout'
        nested = root / 'scripts' / 'nested'
        nested.mkdir(parents=True)
        git(root, 'init', '--quiet')
        first = 'scripts/nested/first.py'
        added = 'helpers/second.sh'
        self.write_source(root, first)
        self.write_source(root, added)
        git(root, 'add', '--', first)

        host, _, _ = self.launch(nested, cli=True)
        host.assert_success(host.request('GET', host.shell))
        initial = json.loads(host.assert_success(host.refresh()))
        git(root, 'add', '--', added)
        self.assertEqual(json.loads(host.assert_success(host.snapshot())), initial)
        updated = json.loads(host.assert_success(host.refresh()))
        for snapshot, expected in ((initial, {first}), (updated, {first, added})):
            self.assertFalse(snapshot['stale'])
            self.assertEqual({module['relativePath'] for folder in snapshot['folders']
                              for module in folder['modules']}, expected)

    def assert_refresh_commands(self, trace, root, operations, *, with_worker=False):
        commands = {'discovery': ['rev-parse', '--show-toplevel'],
                    'index': ['ls-files', '--stage', '-z']}
        actual = [json.loads(line) for line in trace.read_text(encoding='utf-8').splitlines()]
        startup = actual.pop(0)
        self.assertEqual(startup[0], 'startup')
        if with_worker:
            binary = str((self.install / 'bin' / 'shapito').resolve(strict=True))
            self.assertIn('--go-worker', startup[1])
            flag = startup[1].index('--go-worker')
            self.assertEqual(startup[1][flag + 1], binary)
            expected = [['subprocess.Popen', [binary, '_go-worker']]] * operations.count('index')
            self.assertEqual([event for event in actual if event[0] == 'subprocess.Popen'
                              and event[1][0] == binary], expected)
            actual = [event for event in actual if event not in expected]
        self.assertEqual(len(actual), len(operations), actual)
        for event, operation in zip(actual, operations):
            self.assertEqual(event[0], 'subprocess.Popen', event)
            executable, *args = event[1]
            self.assertEqual(Path(executable).name, 'git')
            self.assertEqual(args, ['-C', str(root), '-c', 'core.fsmonitor=false',
                                    '-c', 'core.hooksPath=/dev/null', *commands[operation]])

    def test_shipped_browser_renders_navigates_and_recovers(self):
        root = self.clone('browser checkout')
        warning_path = 'missing-<b data-map-sentinel>.py'
        self.write_source(root, warning_path)
        git(root, 'add', '--', warning_path)
        (root / warning_path).unlink()
        host, url, trace = self.launch(root, cli=False)
        document = LaunchDocument()
        document.feed(host.assert_success(host.request('GET', host.shell)).decode('utf-8'))
        index = root / '.git' / 'index'
        initial = index.read_bytes()
        self.write_source(root, NEW_SOURCE)
        git(root, 'add', '--', NEW_SOURCE)
        staged = self.scratch / 'staged-index'
        staged.write_bytes(index.read_bytes())
        index.write_bytes(initial)
        run = subprocess.run(
            ['node', str(Path(__file__).with_name('test_project_map_dom.js')), url,
             str(index), str(staged), str(trace), FOLDER, MODULE, NEW_SOURCE, warning_path],
            input=json.dumps(document.tokens), text=True, capture_output=True, timeout=20,
        )
        self.assertEqual(run.returncode, 0, run.stderr or run.stdout)
        self.assert_refresh_commands(trace, root, ['discovery', 'index', 'index', 'index', 'index'])

    def worker(self, batch):
        binary = self.install / 'bin' / 'shapito'
        return subprocess.run([binary, '_go-worker'], input=json.dumps(batch),
                              capture_output=True, text=True, timeout=5, cwd=self.scratch,
                              env={'PATH': str(self.scratch)})

    @staticmethod
    def worker_input(identifier, source):
        return {'ID': identifier, 'Source': b64encode(source).decode('ascii')}

    def test_private_worker_returns_located_facts_and_isolates_invalid_source(self):
        missing = self.scratch / 'never-open.py'
        valid = (f'// comment only\npackage healthy\n\nimport "os/exec"\n'
                 f'func run() {{ exec.Command("python3", "{missing}").Run() }}\n').encode()
        batch = {'Version': 1, 'Files': [
            self.worker_input('opaque-x', b'package bad\nimport "fmt"\nfunc ( SECRET_SOURCE'),
            self.worker_input('opaque-y', valid),
        ]}
        run = self.worker(batch)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertNotIn('SECRET_SOURCE', run.stdout + run.stderr)
        results = {result['ID']: result for result in json.loads(run.stdout)}
        self.assertEqual(len(json.loads(run.stdout)), 2)
        self.assertEqual(set(results), {'opaque-x', 'opaque-y'})
        bad, good = results['opaque-x'], results['opaque-y']
        self.assertEqual(bad['Status'], 'invalid')
        self.assertFalse(bad['Imports'])
        self.assertFalse(bad['Launches'])
        self.assertEqual((good['Status'], good['Package']), ('ok', 'healthy'))
        self.assertEqual([(item['Path'], item['Line']) for item in good['Imports']],
                         [('os/exec', 4)])
        self.assertEqual([(item['Path'], item['Line']) for item in good['Launches']],
                         [(str(missing), 5)])
        self.assertEqual(good['CodeLines'], [2, 4, 5])

    def test_private_worker_parses_grouped_and_quoted_module_declarations(self):
        declarations = [
            b'module( // declaration\r\n // path\r\n example.invalid/inner // suffix\r\n)\r\n',
            rb'module "example.invalid/\x69nner"',
            rb'module "example.invalid\057inner"',
            rb'module "example.invalid/\u0069\U0000006ener"',
        ]
        invalid = [
            b'module (\nexample.invalid/inner\nexample.invalid/other\n)\n',
            b'module example.invalid/inner\nmodule (\nexample.invalid/inner\n)\n',
            b'require (\nmodule example.invalid/inner\n)\n',
            rb'module "example.invalid/\qinner"',
            b'module (\nexample.invalid/inner\n',
        ]
        inputs = [dict(ID=str(index), Kind='module', Source=b64encode(source).decode('ascii'))
                  for index, source in enumerate(declarations + invalid)]
        run = self.worker(dict(Version=1, Files=[], Auxiliary=inputs))
        self.assertEqual(run.returncode, 0, run.stderr)
        rows = {row['ID']: row for row in json.loads(run.stdout)}
        for entry in inputs[:len(declarations)]:
            with self.subTest(id=entry['ID']):
                row = rows[entry['ID']]
                self.assertEqual((row['Status'], row['Module']), ('ok', 'example.invalid/inner'))
        for entry in inputs[len(declarations):]:
            with self.subTest(id=entry['ID']):
                self.assertEqual(rows[entry['ID']]['Status'], 'invalid')

    def test_private_worker_rejects_invalid_envelopes_and_ids(self):
        entry = self.worker_input('opaque', b'package valid\n')
        for batch in ({'Version': 0, 'Files': [entry]}, {'Version': 1, 'Files': 'wrong'},
                      {'Version': 1, 'Files': [entry, entry]},
                      {'Version': 1, 'Files': [dict(entry, ID='')]},
                      {'Version': 1, 'Files': [dict(entry, Source='!invalid-base64!')]}):
            with self.subTest(batch=batch):
                run = self.worker(batch)
                self.assertNotEqual(run.returncode, 0)
                self.assertEqual(run.stdout, '')
                self.assertNotIn('!invalid-base64!', run.stderr)
        empty = self.worker({'Version': 1, 'Files': []})
        self.assertEqual(empty.returncode, 0, empty.stderr)
        self.assertEqual(json.loads(empty.stdout), [])

    def go_checkout(self):
        root = self.scratch / 'go cases'
        root.mkdir()
        git(root, 'init', '--quiet')
        sources = {
            'go.mod': 'module example.invalid/outer\n',
            'nested/go.mod': 'module example.invalid/inner\n',
            'nested/pkg/a.go': 'package pkg\nimport "example.invalid/inner/pkg"\n',
            'nested/pkg/b.go': 'package pkg\n',
            'nested/pkg/pkg_test.go': 'package pkg_test\n',
            'nested/ambiguous/a.go': 'package first\n',
            'nested/ambiguous/b.go': 'package second\n',
            'app/main.go': ('package app\nimport (\n "example.invalid/inner/pkg"\n'
                            ' "example.invalid/inner/ambiguous"\n'
                            ' "example.invalid/outer/nested/pkg"\n "fmt"\n)\n'),
            'app/broken.go': 'package app\nimport "example.invalid/inner/pkg"\nfunc ( PRIVATE_SOURCE_MARKER',
            'scripts/healthy.py': 'pass\n',
            'scripts/healthy.sh': '#!/bin/sh\ntrue\n',
        }
        for path, source in sources.items():
            self.write_source(root, path)
            (root / path).write_text(source, encoding='utf-8')
        git(root, 'add', '--', *sources)
        return root, sources

    def test_installed_refresh_resolves_nested_package_and_recovers_after_parse_failure(self):
        root, _ = self.go_checkout()
        host, _, trace = self.launch(root / 'app', cli=True)
        host.assert_success(host.request('GET', host.shell))
        initial = json.loads(host.assert_success(host.refresh()))
        self.assertFalse(initial['complete'])
        self.assertEqual({issue['path'] for issue in initial['issues']}, {'app/broken.go'})
        self.assertNotIn('PRIVATE_SOURCE_MARKER', json.dumps(initial))
        expected = {('app/main.go', 'nested/pkg/a.go'), ('app/main.go', 'nested/pkg/b.go'),
                    ('nested/pkg/a.go', 'nested/pkg/b.go')}
        self.assert_links(initial, expected)
        (root / 'app/broken.go').write_text('package app\n', encoding='utf-8')
        updated = json.loads(host.assert_success(host.refresh()))
        self.assertGreater(updated['generation'], initial['generation'])
        self.assertTrue(updated['complete'])
        self.assertEqual(updated['issues'], [])
        self.assert_links(updated, expected)
        self.assert_refresh_commands(trace, root, ['discovery', 'index', 'index'], with_worker=True)

    def assert_links(self, snapshot, expected):
        self.assertCountEqual([(link['source'], link['target']) for link in snapshot['links']],
                              expected)

    def test_worker_failures_preserve_other_sources_and_reap_child(self):
        root, sources = self.go_checkout()
        for behavior in ('missing', 'stalled', 'invalid'):
            with self.subTest(behavior=behavior):
                worker = self.scratch / behavior
                observation = self.scratch / f'{behavior}.json'
                if behavior != 'missing':
                    worker.write_text(
                        f'#!{sys.executable}\nimport json, os, sys, time\n'
                        f'with open({str(observation)!r}, "w") as out:\n'
                        '    batch = json.load(sys.stdin)\n'
                        '    json.dump([os.getpid(), batch], out)\n'
                        + ('time.sleep(60)\n' if behavior == 'stalled' else
                           'rows = [dict(ID=item["ID"], Status="ok", Package="PRIVATE_REPLY_MARKER", '
                           'Imports=[], Launches=[], CodeLines=[1]) for item in batch["Files"]]\n'
                           'rows[0]["ID"] = "unsolicited"\nprint(json.dumps(rows))\n'),
                        encoding='utf-8')
                    worker.chmod(0o700)
                host, _, trace = self.launch(root / 'app', cli=False, worker=worker)
                started = time.monotonic()
                with ExitStack() as cleanup:
                    connection = HTTPConnection('127.0.0.1', host.port, timeout=10)
                    cleanup.callback(connection.close)
                    connection.request('POST', '/api/refresh', headers={
                        'Origin': host.origin, 'Authorization': f'Bearer {host.secret}',
                    })
                    response = connection.getresponse()
                    snapshot = json.loads(host.assert_success((response.status, response.read())))
                self.assertLess(time.monotonic() - started, 10)
                self.assertFalse(snapshot['complete'])
                self.assertEqual({issue['path'] for issue in snapshot['issues']},
                                 {path for path in sources if path.endswith('.go')})
                self.assertTrue(all(set(issue) == {'path', 'stage', 'reason'}
                                    for issue in snapshot['issues']))
                self.assertNotIn('PRIVATE_REPLY_MARKER', json.dumps(snapshot))
                self.assertNotIn('PRIVATE_SOURCE_MARKER', json.dumps(snapshot))
                self.assert_links(snapshot, set())
                visible = {module['relativePath'] for folder in snapshot['folders']
                           for module in folder['modules']}
                self.assertTrue({'scripts/healthy.py', 'scripts/healthy.sh'} <= visible)
                worker_events = [event for event in map(json.loads, trace.read_text().splitlines())
                                 if event[0] == 'subprocess.Popen' and event[1][0] == str(worker)]
                self.assertEqual(worker_events, [['subprocess.Popen', [str(worker), '_go-worker']]])
                if behavior != 'missing':
                    pid, batch = json.loads(observation.read_text(encoding='utf-8'))
                    self.assertEqual(batch['Version'], 1)
                    ids = [item['ID'] for item in batch['Files']]
                    self.assertEqual(len(ids), len(set(ids)))
                    self.assertTrue(all(isinstance(key, str) and key for key in ids))
                    self.assertFalse(set(ids) & set(sources))
                    self.assertTrue(all(set(item) == {'ID', 'Source'} for item in batch['Files']))
                    self.assertCountEqual([b64decode(item['Source'], validate=True)
                                           for item in batch['Files']],
                                          [source.encode() for path, source in sources.items()
                                           if path.endswith('.go')])
                    with self.assertRaises(ProcessLookupError):
                        os.kill(pid, 0)


class GoImportResolutionTests(unittest.TestCase):
    def test_nested_module_and_unambiguous_package_identity_from_facts(self):
        from project_map.go_adapter import resolve_go_imports

        sources = {
            'app.go': b'package main\n',
            'nested/lib/a.go': b'package lib\n',
            'nested/lib/b.go': b'package lib\n',
            'nested/lib/lib_test.go': b'package lib_test\n',
            'nested/conflict/a.go': b'package one\n',
            'nested/conflict/b.go': b'package two\n',
            'broken.go': b'package broken\nfunc (',
        }
        facts = [dict(relativePath=path, rawRelativePath=path.encode(), content=source,
                      firstLine=source.splitlines()[0].decode(), executable=False)
                 for path, source in sources.items()]

        manifests = {
            b'go.mod': dict(Status='ok', Module='example.invalid/outer',
                            Requirements=[], Replacements=[]),
            b'nested/go.mod': dict(Status='ok', Module='example.invalid/inner',
                                   Requirements=[], Replacements=[]),
        }
        facts.extend(dict(rawRelativePath=path, content=None) for path in manifests)

        def parsed(package, *imports, status='ok'):
            return dict(Status=status, Package=package,
                        Imports=[dict(Path=path, Line=2) for path in imports],
                        Launches=[], CodeLines=[1] if status == 'ok' else [])

        target = 'example.invalid/inner/lib'
        results = {
            b'app.go': parsed('main', target, 'example.invalid/inner/conflict',
                              'example.invalid/outer/nested/lib', 'fmt'),
            b'nested/lib/a.go': parsed('lib', target),
            b'nested/lib/b.go': parsed('lib'),
            b'nested/lib/lib_test.go': parsed('lib_test'),
            b'nested/conflict/a.go': parsed('one'),
            b'nested/conflict/b.go': parsed('two'),
            b'broken.go': parsed('', target, status='invalid'),
        }
        self.assertCountEqual(resolve_go_imports(facts, results, configuration=manifests), [
            (b'app.go', b'nested/lib/a.go'), (b'app.go', b'nested/lib/b.go'),
            (b'nested/lib/a.go', b'nested/lib/b.go'),
        ])
