"""Platform probes for the project map, using disposable local fixtures."""

from base64 import b64encode
from contextlib import ExitStack
import errno
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
from queue import Queue
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from threading import Thread
import unittest
from urllib.parse import urljoin, urlsplit
from urllib.request import ProxyHandler, Request, build_opener


def git(checkout, *args, guarded=False):
    env = {name: os.environ[name] for name in ('PATH', 'SYSTEMROOT') if name in os.environ}
    env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull, LC_ALL='C')
    options = []
    if guarded:
        env['GIT_OPTIONAL_LOCKS'] = '0'
        options = ['-c', 'core.fsmonitor=false', '-c', f'core.hooksPath={os.devnull}']
    executable = shutil.which('git')
    return subprocess.run(
        [executable, '-C', str(checkout), *options, *args], env=env,
        capture_output=True, check=True, timeout=10,
    ).stdout


class OriginRecorder(BaseHTTPRequestHandler):
    def do_POST(self):
        self.server.received.put((self.path, self.headers.get_all('Origin')))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *_args):
        pass


class ProjectMapTrials(unittest.TestCase):
    def setUp(self):
        fixture = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(fixture).resolve()

    def checkout(self, name):
        checkout = self.root / name
        checkout.mkdir()
        git(checkout, 'init', '--quiet')
        return checkout

    def test_nested_discovery_selects_each_checkout(self):
        for name in ('checkout one', 'elsewhere'):
            checkout = self.checkout(name)
            nested = checkout / 'source' / 'nested'
            nested.mkdir(parents=True)
            with self.subTest(checkout=name):
                output = git(nested, 'rev-parse', '--show-toplevel', guarded=True)
                self.assertEqual(output, os.fsencode(checkout) + b'\n')
        with self.assertRaises(subprocess.CalledProcessError):
            git(self.root, 'rev-parse', '--show-toplevel', guarded=True)

    def test_index_listing_preserves_names_and_disables_monitor(self):
        checkout = self.checkout('checkout')
        names = ('plain.py', 'line\nbreak.py', 'tab\tname.py', 'tab name.py')
        for name in names:
            (checkout / name).write_text('pass\n', encoding='utf-8')
        git(checkout, 'add', '--', *names)
        expected = sorted(os.fsencode(name) for name in names)
        marker = self.root / 'monitor marker'
        hook = self.root / 'fixture-monitor'
        hook.write_text(
            f'#!/bin/sh\nprintf ran > {shlex.quote(str(marker))}\nexit 1\n',
            encoding='utf-8',
        )
        hook.chmod(0o700)
        git(checkout, 'config', 'core.fsmonitor', str(hook))

        control = git(checkout, 'ls-files', '--stage', '-z')
        self.assertEqual(marker.read_bytes(), b'ran')
        marker.unlink()
        guarded = git(checkout, 'ls-files', '--stage', '-z', guarded=True)
        self.assertFalse(marker.exists())
        for output in (control, guarded):
            records = output.split(b'\0')
            self.assertEqual(records.pop(), b'')
            self.assertEqual(sorted(record.split(b'\t', 1)[1] for record in records), expected)

    def test_descriptor_opens_refuse_linked_directory_and_leaf(self):
        checkout = self.root / 'checkout'
        outside = self.root / 'outside'
        checkout.mkdir()
        outside.mkdir()
        (checkout / 'source').mkdir()
        (checkout / 'source' / 'regular.py').write_bytes(b'local')
        target = outside / 'regular.py'
        target.write_bytes(b'external')
        (checkout / 'linked-dir').symlink_to(outside, target_is_directory=True)
        (checkout / 'source' / 'linked.py').symlink_to(target)

        directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        leaf_flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        with ExitStack() as handles:
            root_fd = os.open(checkout, directory_flags)
            handles.callback(os.close, root_fd)
            source_fd = os.open('source', directory_flags, dir_fd=root_fd)
            handles.callback(os.close, source_fd)
            regular_fd = os.open('regular.py', leaf_flags, dir_fd=source_fd)
            handles.callback(os.close, regular_fd)
            self.assertEqual(os.read(regular_fd, 16), b'local')

            for name, flags, parent_fd in (
                ('linked-dir', directory_flags, root_fd),
                ('linked.py', leaf_flags, source_fd),
            ):
                with self.subTest(name=name):
                    with self.assertRaises(OSError) as rejected:
                        opened = os.open(name, flags, dir_fd=parent_fd)
                        os.close(opened)
                    self.assertIn(rejected.exception.errno, (errno.ELOOP, errno.ENOTDIR))

    def listener(self):
        server = self.enterContext(HTTPServer(('127.0.0.1', 0), OriginRecorder))
        server.received = Queue()
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.01})
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        return server, f'http://127.0.0.1:{server.server_port}'

    def test_loopback_post_preserves_supplied_origin_and_drops_fragment(self):
        receiver, map_origin = self.listener()
        foreign, foreign_origin = self.listener()
        opener = build_opener(ProxyHandler({}))
        for page, destination, expected_origin in (
            (f'{map_origin}/map#fixture-secret', '/refresh?trial=1#client-only', map_origin),
            (f'{foreign_origin}/page', f'{map_origin}/refresh?trial=1', foreign_origin),
        ):
            with self.subTest(page=page):
                parsed = urlsplit(page)
                request = Request(
                    urljoin(page, destination), data=b'',
                    headers={'Origin': f'{parsed.scheme}://{parsed.netloc}'},
                )
                with opener.open(request, timeout=5) as response:
                    self.assertEqual(response.status, 204)
                self.assertEqual(
                    receiver.received.get_nowait(), ('/refresh?trial=1', [expected_origin]),
                )
                self.assertTrue(foreign.received.empty())

    def test_go_parser_batch_keeps_healthy_package_facts_after_bad_input(self):
        probe = Path(__file__).with_name('testdata') / 'project_map' / 'parser_probe.go.txt'
        source = self.root / 'probe.go'
        shutil.copyfile(probe, source)
        executable = self.root / 'parser-probe'
        env = dict(os.environ, GOTOOLCHAIN='local', GOPROXY='off', GOSUMDB='off',
                   GOFLAGS='', GOWORK='off', CGO_ENABLED='0')
        build = subprocess.run(['go', 'build', '-o', executable, source], env=env,
                               capture_output=True, text=True, timeout=120)
        self.assertEqual(build.returncode, 0, build.stderr)
        checkout = self.checkout('Go layout')
        (checkout / 'shared').mkdir()
        (checkout / 'go.mod').write_text('module example.invalid/trial\n', encoding='utf-8')
        sources = [
            ('broken', 'broken.go', 'package main\nfunc ('),
            ('first', 'shared/first.go', 'package shared\nimport "example.invalid/trial/shared"\n'),
            ('second', 'shared/second.go', 'package shared\n'),
            ('tests', 'shared/shared_test.go', 'package shared_test\n'),
            ('entry', 'main.go', 'package main\nimport ("fmt"; "example.invalid/trial/shared")\n'),
        ]
        for _, path, text in sources:
            (checkout / path).write_text(text, encoding='utf-8')
        git(checkout, 'add', '--', 'go.mod', *(path for _, path, _ in sources))
        files = [{'ID': key, 'Source': b64encode((checkout / path).read_bytes()).decode('ascii')}
                 for key, path, _ in sources]
        run = subprocess.run([executable], input=json.dumps({'Version': 1, 'Files': files}),
                             capture_output=True, text=True, check=True, timeout=5)
        self.assertEqual(json.loads(run.stdout), [
            {'ID': 'broken', 'Status': 'invalid', 'Package': '', 'Imports': []},
            {'ID': 'first', 'Status': 'ok', 'Package': 'shared',
             'Imports': ['example.invalid/trial/shared']},
            {'ID': 'second', 'Status': 'ok', 'Package': 'shared', 'Imports': []},
            {'ID': 'tests', 'Status': 'ok', 'Package': 'shared_test', 'Imports': []},
            {'ID': 'entry', 'Status': 'ok', 'Package': 'main',
             'Imports': ['fmt', 'example.invalid/trial/shared']},
        ])
        unsupported = subprocess.run([executable], input='{"Version": 0}',
                                     capture_output=True, text=True, timeout=5)
        self.assertEqual((unsupported.returncode, unsupported.stdout), (2, ''))

    def test_mock_worker_terminates_after_timeout(self):
        worker = (
            'import json, sys, time\n'
            'batch = json.load(sys.stdin)\n'
            'print(batch["ID"], flush=True)\n'
            'if batch["stall"]:\n'
            '    time.sleep(60)\n'
        )
        command = [sys.executable, '-I', '-c', worker]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) as process:
            out, err = process.communicate('{"ID":"healthy","stall":false}', timeout=5)
            self.assertEqual((process.returncode, out, err), (0, 'healthy\n', ''))

        deadline = time.monotonic() + 5
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) as process:
            try:
                with self.assertRaises(subprocess.TimeoutExpired):
                    process.communicate('{"ID":"stalled","stall":true}', timeout=1)
            finally:
                if process.poll() is None:
                    process.kill()
                out, err = process.communicate(timeout=max(0, deadline - time.monotonic()))
            self.assertLess(time.monotonic(), deadline)
            self.assertLess(process.returncode, 0)
            self.assertEqual((out, err), ('stalled\n', ''))

    def test_python_layout_relative_import_and_prototype_line_count(self):
        checkout = self.checkout('python layout')
        sources = {
            'app/parts/__init__.py': 'def helper():\n    return "binding"\n',
            'app/parts/helper.py': 'value = "dotted module"\n',
            'app/parts/sibling.py': 'value = "relative module"\n',
            'app/parts/entry.py': (
                '# excluded\n\nfrom . import helper, sibling\n'
                'print(helper(), sibling.value)  # included\n'
                'import app.parts.helper as explicit\nprint(explicit.value)\n'
            ),
            'tests/test_parts.py': 'assert True\n',
            'root.py': '# excluded\npass\n',
        }
        for path, source in sources.items():
            target = checkout / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(source, encoding='utf-8')
        git(checkout, 'add', '--', *sources)
        run = subprocess.run([sys.executable, '-E', '-B', '-m', 'app.parts.entry'],
                             cwd=checkout, capture_output=True, text=True, check=True, timeout=5)
        self.assertEqual(run.stdout, 'binding relative module\ndotted module\n')

        # The prototype groups production files by the first path component.
        groups = {}
        for path in git(checkout, 'ls-files', '-z', '--', '*.py').decode().split('\0')[:-1]:
            if path.startswith('tests/') or Path(path).name.startswith(('test_', 'conftest')):
                continue
            group = path.split('/')[0] if '/' in path else '(корень)'
            code_lines = sum(bool(line.strip()) and not line.strip().startswith('#')
                             for line in sources[path].split('\n'))
            groups.setdefault(group, []).append(code_lines)
        self.assertEqual({group: (len(lines), sum(lines)) for group, lines in groups.items()},
                         {'app': (4, 8), '(корень)': (1, 1)})

    def test_shell_quoted_source_heredoc_and_fixed_working_directory(self):
        checkout = self.checkout('shell layout')
        scripts = checkout / 'worker space'
        scripts.mkdir()
        (scripts / 'library.sh').write_text("printf '%s\\n' library\n", encoding='utf-8')
        (scripts / 'worker.py').write_text('print("worker")\n', encoding='utf-8')
        (scripts / 'alternate.py').write_text('print("alternate")\n', encoding='utf-8')
        launcher = checkout / 'entry.sh'
        launcher.write_text(
            '. "$(dirname "$0")/worker space/library.sh"\n'
            'IFS= read -r example <<\'EXAMPLE\'\n'
            'python3 ./alternate.py\n'
            'EXAMPLE\n'
            'printf "heredoc: %s\\n" "$example"\n'
            '(cd "$(dirname "$0")/worker space" && python3 ./worker.py)\n'
            '(cd "$(dirname "$0")/worker space" && python3 "$1")\n',
            encoding='utf-8',
        )
        git(checkout, 'add', '--', 'entry.sh', 'worker space')
        for dynamic, expected in (('./alternate.py', 'alternate'), ('./worker.py', 'worker')):
            with self.subTest(dynamic=dynamic):
                env = {'PATH': str(Path(sys.executable).parent) + os.pathsep + os.defpath}
                run = subprocess.run(['/bin/sh', launcher, dynamic], cwd=self.root, env=env,
                                     capture_output=True, text=True, check=True, timeout=5)
                self.assertEqual(run.stdout,
                                 f'library\nheredoc: python3 ./alternate.py\nworker\n{expected}\n')
