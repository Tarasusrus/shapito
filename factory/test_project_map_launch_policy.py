"""Exercise the launch script with the document's referrer policy."""

import shutil
import subprocess
import unittest
from urllib.parse import urljoin
from urllib.request import urlopen

import test_project_map_launch as launch_tests


class LaunchPolicyTests(unittest.TestCase):
    setUp = launch_tests.LaunchTests.setUp
    checkout = launch_tests.LaunchTests.checkout
    add_source = launch_tests.LaunchTests.add_source
    start = launch_tests.LaunchTests.start
    stop = staticmethod(launch_tests.LaunchTests.stop)

    @unittest.skipUnless(shutil.which('node'), 'Node is needed to exercise the launch script')
    def test_document_policy_preserves_origin_on_the_initial_refresh(self):
        self.start()
        page = launch_tests.LaunchPage()
        launch = f'{self.origin}{self.shell}#{self.secret}'
        with urlopen(urljoin(launch, self.shell), timeout=3) as response:
            policy = response.headers['Referrer-Policy']
            page.feed(response.read().decode())
        self.assertTrue(page.script)
        result = subprocess.run(['node', '-e', '''
const assert = require('node:assert/strict');
const [launch, asset, documentPolicy] = process.argv.slice(1);
const networkFetch = global.fetch;
(async () => {
    const script = await networkFetch(asset);
    assert.equal(script.status, 200);
    global.location = new URL(launch);
    global.history = {replaceState(_state, _title, path) {
        location = new URL(path, location);
    }};
    const button = {addEventListener() {}};
    const status = {};
    global.document = {getElementById(id) { return {refresh: button, status}[id]; }};
    global.createScreens = () => ({show() {}});
    const requests = [];
    global.fetch = async (path, options) => {
        const url = new URL(path, location);
        assert.equal(url.origin, location.origin);
        assert.equal(options.method, 'POST');
        const headers = new Headers(options.headers);
        const policy = options.referrerPolicy || documentPolicy;
        // Fetch serializes a same-origin POST's Origin as null under no-referrer.
        assert.ok(['no-referrer', 'same-origin'].includes(policy));
        headers.set('Origin', policy === 'no-referrer' ? 'null' : location.origin);
        const response = await networkFetch(url, {...options, headers});
        requests.push(response.status);
        return response;
    };
    eval(await script.text());
    for (let i = 0; button.disabled && i < 100; i++) {
        await new Promise(resolve => setTimeout(resolve, 20));
    }
    assert.deepEqual(requests, [200]);
})().catch(error => { console.error(error.message); process.exitCode = 1; });
''', launch, urljoin(launch, page.script), policy or ''], timeout=10)
        self.assertEqual(result.returncode, 0)
