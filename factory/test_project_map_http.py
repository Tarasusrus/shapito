"""Exercise the local map process over real HTTP with disposable Git checkouts."""

from html.parser import HTMLParser
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.parse import urlencode, urljoin, urlsplit
from unittest.mock import patch

from test_project_map_trials import git


SERVER = Path(__file__).with_name('map_server.py')
SENTINELS = ('CREDENTIAL_SENTINEL', 'COMMAND_INPUT_SENTINEL', 'CONVERSATION_SENTINEL')
RAW_ERROR = 'fixture raw Git error: ' + ' '.join(SENTINELS)

# Observe real listeners and calls to the adapter's public collection boundary.
OBSERVE_HOST = '''
from contextlib import contextmanager
import json
from pathlib import Path
import runpy
import socket
import sys

trace, server, *args = sys.argv[1:]
sys.path.insert(0, str(Path(server).parent))
from project_map import repository


def observe(event):
    with open(trace, 'a', encoding='utf-8') as stream:
        stream.write(json.dumps(event) + '\\n')


class ObservedSocket(socket.socket):
    def bind(self, address):
        self.requested_address = address
        return super().bind(address)

    def listen(self, *args):
        super().listen(*args)
        observe(['listen', self.family.name, getattr(self, 'requested_address', None),
                 self.getsockname()])


pin_checkout = repository.pin_checkout


@contextmanager
def traced_checkout(*args, **kwargs):
    with pin_checkout(*args, **kwargs) as checkout:
        collect = checkout.collect

        def traced_collect():
            observe(['collect', str(checkout.root)])
            return collect()

        checkout.collect = traced_collect
        yield checkout


repository.pin_checkout = traced_checkout
socket.socket = ObservedSocket
sys.argv = [server, *args]
runpy.run_path(server, run_name='__main__')
'''


class AssetReferences(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ('script', 'img') and attrs.get('src'):
            self.urls.add(attrs['src'])
        if tag == 'link' and attrs.get('href'):
            self.urls.add(attrs['href'])


class MapHTTPTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(SERVER.is_file(), 'The project map HTTP host is missing')
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.selected = self.checkout('selected-checkout-sentinel', 'selected-module.go')
        self.sibling = self.checkout('sibling-checkout-sentinel', 'foreign-module.py')
        self.mode = self.temp / 'git-mode'
        self.mode.write_text('ok', encoding='utf-8')
        self.bin = self.temp / 'bin'
        self.bin.mkdir()
        shim = self.bin / 'git'
        shim.write_text(
            '#!/bin/sh\n'
            f'mode=$(cat {shlex.quote(str(self.mode))})\n'
            'for arg do\n'
            '    if [ "$mode:$arg" = discovery:rev-parse ] || '
            '[ "$mode:$arg" = index:ls-files ]; then\n'
            f'        printf "%s\\n" {shlex.quote(RAW_ERROR)} >&2\n'
            '        exit 19\n'
            '    fi\n'
            'done\n'
            f'exec {shlex.quote(shutil.which("git"))} "$@"\n', encoding='utf-8')
        shim.chmod(0o700)
        self.launch_count = 0

    def checkout(self, name, module):
        root = self.temp / name
        root.mkdir()
        git(root, 'init', '--quiet')
        self.add_source(root, module)
        return root

    def add_source(self, root, module):
        path = root / module
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('# FIRST_LINE_CHECKOUT_SENTINEL\n', encoding='utf-8')
        git(root, 'add', '--', module)

    def start(self, expect_failure=False):
        self.launch_count += 1
        run = self.temp / str(self.launch_count)
        run.mkdir()
        self.trace = run / 'trace.jsonl'
        self.diagnostics = run / 'diagnostics.jsonl'
        output = run / 'output'
        env = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ['PATH'])
        with output.open('wb') as stream:
            process = subprocess.Popen(
                [sys.executable, '-u', '-c', OBSERVE_HOST, str(self.trace), str(SERVER),
                 str(self.selected), '--diagnostics', str(self.diagnostics)],
                env=env, stdout=stream, stderr=subprocess.STDOUT,
            )
        self.process = process
        self.addCleanup(self.stop, process)
        if expect_failure:
            self.assertNotEqual(process.wait(timeout=10), 0)
            return output.read_text(encoding='utf-8')
        deadline = time.monotonic() + 10
        match = None
        while time.monotonic() < deadline:
            text = output.read_text(encoding='utf-8')
            match = re.search(r'http://[^\s]+', text)
            if match or process.poll() is not None:
                break
            time.sleep(0.02)
        self.assertIsNotNone(match, 'The host did not emit a launch URL')
        url = urlsplit(match[0])
        self.assertEqual(url.hostname, '127.0.0.1')
        self.assertTrue(url.port)
        self.assertFalse(url.query)
        self.assertTrue(url.fragment, 'The launch URL needs a secret fragment')
        self.origin = f'{url.scheme}://{url.netloc}'
        self.port, self.host, self.secret = url.port, url.netloc, url.fragment
        self.shell = url.path or '/'

    @staticmethod
    def stop(process):
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)

    def events(self):
        if not self.trace.exists():
            return []
        return [json.loads(line) for line in self.trace.read_text(encoding='utf-8').splitlines()]

    def collections(self):
        return [event[1] for event in self.events() if event[0] == 'collect']

    def request(self, method, route, *, secret=None, origin=None, host=None, payload=None):
        headers = {'Host': self.host if host is None else host}
        if secret is not None:
            headers['Authorization'] = f'Bearer {secret}'
        if origin is not None:
            headers['Origin'] = origin
        if payload is not None:
            headers['Content-Type'] = 'application/json'
            payload = json.dumps(payload)
        connection = HTTPConnection('127.0.0.1', self.port, timeout=3)
        try:
            connection.request(method, route, body=payload, headers=headers)
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def refresh(self, **kwargs):
        return self.request('POST', '/api/refresh', secret=self.secret, origin=self.origin, **kwargs)

    def snapshot(self, **kwargs):
        return self.request('GET', '/api/snapshot', secret=self.secret, **kwargs)

    def assert_success(self, response):
        status, body = response
        self.assertIn(status, range(200, 300), body)
        return body

    def assert_private(self, body):
        for marker in (self.selected.name, self.sibling.name, 'selected-module.go',
                       'foreign-module.py', 'FIRST_LINE_CHECKOUT_SENTINEL', self.secret):
            self.assertNotIn(marker.encode(), body)

    def assert_failure(self, response, stage):
        status, body = response
        self.assertGreaterEqual(status, 400)
        self.assertIn(b'git', body.lower())
        self.assertIn(stage.encode(), body.lower())
        for marker in (*SENTINELS, RAW_ERROR, self.secret):
            self.assertNotIn(marker.encode(), body)
        return json.loads(body)

    def test_each_launch_has_one_ephemeral_ipv4_loopback_listener(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(('192.0.2.1', 9))  # Select a local interface without sending traffic.
            network_address = probe.getsockname()[0]
        self.assertFalse(network_address.startswith('127.'))
        for _ in range(2):
            self.start()
            self.assert_success(self.request('GET', self.shell))
            self.assertEqual([event for event in self.events() if event[0] == 'listen'],
                             [['listen', 'AF_INET', ['127.0.0.1', 0], ['127.0.0.1', self.port]]])
            with self.assertRaises(ConnectionRefusedError):
                with socket.create_connection((network_address, self.port), timeout=2):
                    pass
            self.stop(self.process)

    def test_request_gate_rejects_before_collection_or_snapshot_changes(self):
        self.start()
        previous = self.secret
        self.stop(self.process)
        self.start()
        self.assertNotEqual(previous, self.secret)
        self.assert_success(self.refresh())
        original = self.assert_success(self.snapshot())
        self.assertIn(b'selected-module.go', original)
        baseline = self.collections()
        self.add_source(self.selected, 'changed-after-snapshot.sh')
        bad_cases = [
            (None, self.host, self.origin),
            (self.secret + '-wrong', self.host, self.origin),
            (previous, self.host, self.origin),
            (self.secret, f'localhost:{self.port}', self.origin),
            (self.secret, self.host, 'https://other-page.invalid'),
        ]
        for method, route in [('GET', '/api/snapshot'), ('POST', '/api/refresh')]:
            cases = bad_cases if method == 'GET' else [*bad_cases, (self.secret, self.host, None)]
            for index, (secret, host, origin) in enumerate(cases):
                with self.subTest(method=method, case=index):
                    status, body = self.request(method, route, secret=secret, host=host, origin=origin)
                    self.assertIn(status, range(400, 500))
                    self.assert_private(body)
                    self.assertNotIn(b'changed-after-snapshot.sh', body)
                    self.assertEqual(self.collections(), baseline)
                    self.assertEqual(json.loads(self.assert_success(self.snapshot())), json.loads(original))
                    self.assertEqual(self.collections(), baseline)
        self.assertEqual(json.loads(self.assert_success(self.snapshot(origin=self.origin))),
                         json.loads(original))
        self.assert_success(self.refresh())
        self.assertIn(b'changed-after-snapshot.sh', self.assert_success(self.snapshot()))
        self.assertEqual(self.collections(), [*baseline, str(self.selected)])

    def test_public_shell_and_assets_are_checkout_free_and_root_is_pinned(self):
        self.add_source(self.sibling, 'external-directory/sibling-source.py')
        self.add_source(self.selected, 'linked-directory/sibling-source.py')
        (self.selected / 'linked-leaf.py').symlink_to(self.sibling / 'foreign-module.py')
        git(self.selected, 'add', '--', 'linked-leaf.py')
        (self.selected / 'linked-directory/sibling-source.py').unlink()
        (self.selected / 'linked-directory').rmdir()
        (self.selected / 'linked-directory').symlink_to(self.sibling / 'external-directory',
                                                       target_is_directory=True)
        self.start()
        self.assert_success(self.refresh())
        self.assert_pinned_snapshot()
        baseline = self.collections()
        body = self.assert_success(self.request('GET', self.shell))
        self.assert_private(body)
        assets = AssetReferences()
        assets.feed(body.decode('utf-8'))
        for reference in sorted(assets.urls):
            asset = urlsplit(urljoin(self.origin + self.shell, reference))
            self.assertEqual(asset.netloc, self.host)
            route = asset.path + ('?' + asset.query if asset.query else '')
            self.assert_private(self.assert_success(self.request('GET', route)))
        self.assertEqual(self.collections(), baseline)

        query = '?' + urlencode({'root': str(self.sibling)})
        state = {'root': str(self.sibling)}
        for method, route, payload in [('GET', '/api/snapshot', None),
                                       ('POST', '/api/refresh', state)]:
            with self.subTest(method=method):
                before = self.collections()
                status, body = self.request(method, route + query, secret=self.secret,
                                            origin=self.origin, payload=payload)
                self.assertIn(status, range(200, 300) if status < 300 else range(400, 500))
                self.assertNotIn(b'foreign-module.py', body)
                expected = [str(self.selected)] if method == 'POST' and status < 300 else []
                self.assertEqual(self.collections(), [*before, *expected])
                self.assert_pinned_snapshot()

    def assert_pinned_snapshot(self):
        current = self.assert_success(self.snapshot())
        self.assertIn(b'selected-module.go', current)
        graph = json.dumps(json.loads(current)['folders']).encode()
        for marker in (b'linked-leaf.py', b'linked-directory', b'sibling-source.py'):
            self.assertNotIn(marker, graph)
        for marker in (b'foreign-module.py', b'FIRST_LINE_CHECKOUT_SENTINEL'):
            self.assertNotIn(marker, current)

    def test_partial_generation_survives_git_failure_and_can_recover(self):
        missing = 'missing/source.py'
        denied = 'denied.py'
        git(self.selected, 'mv', '--', 'selected-module.go', 'selected-module.py')
        self.add_source(self.selected, missing)
        self.add_source(self.selected, denied)
        (self.selected / missing).unlink()
        injection = f"""
import os
real_open = os.open

def fixture_open(path, *args, **kwargs):
    if os.fsdecode(path).rsplit('/', 1)[-1] == {denied!r} and Path({str(self.mode)!r}).read_text() == 'partial':
        raise PermissionError(13, {RAW_ERROR!r})
    return real_open(path, *args, **kwargs)

os.open = fixture_open
"""
        self.mode.write_text('partial', encoding='utf-8')
        with patch(f'{__name__}.OBSERVE_HOST', OBSERVE_HOST.replace(
                'runpy.run_path(server,', injection + '\nrunpy.run_path(server,', 1)):
            self.start()

        payload = dict(command=SENTINELS[1], conversation=SENTINELS[2])
        partial_body = self.assert_success(self.refresh(payload=payload))
        partial = json.loads(partial_body)
        self.assertEqual(json.loads(self.assert_success(self.snapshot())), partial)
        self.assertEqual(self.collections(), [str(self.selected)])
        with self.subTest(state='partial'):
            self.assertIs(partial.get('complete'), False)
            self.assertIs(partial['stale'], False)
            self.assertIsNotNone(partial.get('generation'))
            self.assertIn('selected-module.py', json.dumps(partial['folders']))
            self.assertCountEqual(partial['issues'], [
                dict(path=path, stage='read', reason='source-unavailable')
                for path in (missing, denied)
            ])

        self.mode.write_text('index', encoding='utf-8')
        self.assert_failure(self.refresh(payload=payload), 'index')
        stale_body = self.assert_success(self.snapshot())
        self.assertEqual(json.loads(stale_body), dict(partial, stale=True))
        self.assertEqual(self.collections(), [str(self.selected)] * 2)

        self.mode.write_text('ok', encoding='utf-8')
        self.add_source(self.selected, missing)
        recovered_body = self.assert_success(self.refresh())
        recovered = json.loads(recovered_body)
        with self.subTest(state='recovered'):
            self.assertIs(recovered.get('complete'), True)
            self.assertIs(recovered['stale'], False)
            self.assertEqual(recovered['issues'], [])
            self.assertNotEqual(recovered['generation'], partial['generation'])
            self.assertIn(missing, json.dumps(recovered['folders']))
        self.assertEqual(json.loads(self.assert_success(self.snapshot())), recovered)
        self.assertEqual(self.collections(), [str(self.selected)] * 3)

        text = self.diagnostics.read_text(encoding='utf-8')
        private = (*SENTINELS, RAW_ERROR, self.secret, str(self.selected),
                   'FIRST_LINE_CHECKOUT_SENTINEL', 'PermissionError')
        for marker in (*private, missing, denied):
            self.assertNotIn(marker, text)
        for body in (partial_body, stale_body, recovered_body):
            for marker in private:
                self.assertNotIn(marker.encode(), body)
        rows = list(map(json.loads, text.splitlines()))
        self.assertEqual(len({row['projectOrRunId'] for row in rows}), 1)
        self.assertTrue(all(row['projectOrRunId'] for row in rows))
        fields = {'operation', 'outcome', 'projectOrRunId'}
        failures = set()
        for row in rows:
            self.assertLessEqual(fields, set(row))
            self.assertLessEqual(set(row), fields | {'stageOrMetric', 'reasonCode'})
            if row['outcome'] in {'failure', 'partial'}:
                failures.add((row['stageOrMetric'], row['reasonCode']))
                if row['stageOrMetric'] == 'index':
                    self.assertEqual((row['operation'], row['outcome']), ('refresh', 'failure'))
        self.assertEqual(failures, {('read', 'source_unavailable'), ('index', 'git_unavailable')})
        self.assertEqual((rows[-1]['operation'], rows[-1]['outcome']), ('refresh', 'success'))

    def test_git_refresh_failures_keep_stale_data_and_allow_retry(self):
        git(self.selected, 'mv', '--', 'selected-module.go', 'selected-module.py')
        self.start()
        self.assertEqual(self.collections(), [])
        self.mode.write_text('index', encoding='utf-8')
        empty = self.assert_failure(self.refresh(), 'index')
        self.assertNotIn('selected-module.py', json.dumps(empty))
        self.assertEqual(self.collections(), [str(self.selected)])

        self.mode.write_text('ok', encoding='utf-8')
        self.add_source(self.selected, 'test-only/test_module.py')
        self.assert_success(self.refresh())
        current = json.loads(self.assert_success(self.snapshot()))
        self.assertEqual(current['testCount'], 1)
        self.assertIn('selected-module.py', json.dumps(current['folders']))
        self.assertNotIn('test-only', json.dumps(current['folders']))
        self.assertEqual(self.collections(), [str(self.selected)] * 2)

        self.mode.write_text('index', encoding='utf-8')
        self.add_source(self.selected, 'new-after-failure.py')
        self.assert_failure(self.refresh(), 'index')
        status, body = self.snapshot()
        self.assertIn(status, range(200, 300))
        stale = json.loads(body)
        self.assertIs(stale['stale'], True)
        self.assertEqual(stale['folders'], current['folders'])
        self.assertEqual(stale['testCount'], current['testCount'])
        self.assertEqual(self.collections(), [str(self.selected)] * 3)

        self.mode.write_text('ok', encoding='utf-8')
        self.assert_success(self.refresh())
        recovered = json.loads(self.assert_success(self.snapshot()))
        self.assertFalse(recovered.get('stale', False))
        self.assertIn('new-after-failure.py', json.dumps(recovered['folders']))
        self.assertEqual(self.collections(), [str(self.selected)] * 4)
        self.assert_refresh_log()

    def assert_refresh_log(self):
        self.assertEqual(stat.S_IMODE(self.diagnostics.stat().st_mode) & 0o077, 0)
        text = self.diagnostics.read_text(encoding='utf-8')
        for marker in (*SENTINELS, RAW_ERROR, self.secret):
            self.assertNotIn(marker, text)
        rows = [json.loads(line) for line in text.splitlines()]
        self.assertTrue(rows)
        mandatory = {'operation', 'projectOrRunId', 'outcome'}
        allowed = mandatory | {'stageOrMetric', 'reasonCode'}
        for row in rows:
            self.assertLessEqual(mandatory, set(row))
            self.assertLessEqual(set(row), allowed)
            for field in row.values():
                self.assertIsInstance(field, str)
                self.assertTrue(field)
        refreshes = [row for row in rows if row['operation'] == 'refresh']
        self.assertEqual([row['outcome'] for row in refreshes],
                         ['failure', 'success', 'failure', 'success'])
        self.assertEqual(len({row['projectOrRunId'] for row in refreshes}), 1)
        for row in refreshes[::2]:
            self.assertEqual(row['stageOrMetric'], 'index')
            self.assertRegex(row['reasonCode'], r'\A[a-z][a-z0-9_-]*\Z')

    def test_git_discovery_failure_exits_safely_and_can_relaunch(self):
        self.mode.write_text('discovery', encoding='utf-8')
        output = self.start(expect_failure=True)
        self.assertIn('git', output.lower())
        self.assertIn('discovery', output.lower())
        self.assertNotIn('http://', output)
        for marker in (*SENTINELS, RAW_ERROR):
            self.assertNotIn(marker, output)
        self.assertEqual(self.events(), [])
        self.mode.write_text('ok', encoding='utf-8')
        self.start()
        self.assert_success(self.refresh())
        self.assertIn(b'selected-module.go', self.assert_success(self.snapshot()))
        self.assertEqual(self.collections(), [str(self.selected)])
