"""Check launch-page requests and diagnostics for failed startup."""

from html.parser import HTMLParser
import json
import shutil
import stat
import subprocess
import unittest
from urllib.parse import urljoin

import test_project_map_http as http


class LaunchPage(HTMLParser):
    script = None
    refresh_button = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'script':
            self.script = attrs.get('src')
        if tag == 'button' and attrs.get('id') == 'refresh':
            self.refresh_button = True


class LaunchTests(unittest.TestCase):
    setUp = http.MapHTTPTests.setUp
    checkout = http.MapHTTPTests.checkout
    add_source = http.MapHTTPTests.add_source
    start = http.MapHTTPTests.start
    stop = staticmethod(http.MapHTTPTests.stop)
    events = http.MapHTTPTests.events
    collections = http.MapHTTPTests.collections
    request = http.MapHTTPTests.request
    snapshot = http.MapHTTPTests.snapshot
    assert_success = http.MapHTTPTests.assert_success
    assert_pinned_snapshot = http.MapHTTPTests.assert_pinned_snapshot

    def test_startup_failure_writes_safe_typed_record(self):
        self.mode.write_text('discovery', encoding='utf-8')
        self.start(expect_failure=True)
        self.assertEqual(stat.S_IMODE(self.diagnostics.stat().st_mode) & 0o077, 0)
        text = self.diagnostics.read_text(encoding='utf-8')
        for marker in (*http.SENTINELS, http.RAW_ERROR):
            self.assertNotIn(marker, text)
        row, = map(json.loads, text.splitlines())
        project = row.pop('projectOrRunId')
        self.assertIsInstance(project, str)
        self.assertTrue(project)
        self.assertEqual(row, dict(operation='startup', outcome='failure',
                                   stageOrMetric='discovery', reasonCode='git_unavailable'))

    @unittest.skipUnless(shutil.which('node'), 'Node is needed to exercise the launch script')
    def test_launch_script_loads_and_retries_from_the_printed_link(self):
        self.start()
        page = LaunchPage()
        page.feed(self.assert_success(self.request('GET', self.shell)).decode())
        self.assertTrue(page.refresh_button)
        self.assertTrue(page.script)
        launch = f'{self.origin}{self.shell}#{self.secret}'
        subprocess.run(['node', '-e', '''
const assert = require('node:assert/strict');
const fs = require('node:fs');
const [launch, asset, mode] = process.argv.slice(1);
const networkFetch = global.fetch;
(async () => {
    const script = await networkFetch(asset);
    assert.equal(script.status, 200);
    global.location = new URL(launch);
    global.history = {replaceState(_state, _title, path) {
        location = new URL(path, location);
    }};
    const button = {addEventListener(event, handler) {
        assert.equal(event, 'click');
        this.click = handler;
    }};
    const status = {};
    global.document = {getElementById(id) {
        return {refresh: button, status}[id];
    }};
    global.createScreens = () => ({show() {}});
    const requests = [];
    global.fetch = async (path, options) => {
        assert.equal(location.hash, '');
        const url = new URL(path, location);
        assert.equal(url.href, `${location.origin}/api/refresh`);
        assert.equal(options.method, 'POST');
        assert.equal(new Headers(options.headers).has('Origin'), false);
        const headers = new Headers(options.headers);
        assert.equal(headers.get('Authorization'), `Bearer ${new URL(launch).hash.slice(1)}`);
        // Supply the browser-generated header for this same-origin POST.
        headers.set('Origin', location.origin);
        const response = await networkFetch(url, {...options, headers});
        requests.push(response.status);
        return response;
    };
    eval(await script.text());
    for (let i = 0; button.disabled && i < 100; i++) {
        await new Promise(resolve => setTimeout(resolve, 20));
    }
    assert.deepEqual(requests, [200]);
    fs.writeFileSync(mode, 'index');
    await button.click();
    assert.match(status.textContent, /Git.*index/);
    fs.writeFileSync(mode, 'ok');
    await button.click();
    assert.deepEqual(requests, [200, 503, 200]);
    assert.doesNotMatch(status.textContent, /Git.*index/);
})().catch(error => { console.error(error.message); process.exitCode = 1; });
''', launch, urljoin(launch, page.script), str(self.mode)], check=True, timeout=10)
        self.assertEqual(self.collections(), [str(self.selected)] * 3)
        self.assert_pinned_snapshot()
