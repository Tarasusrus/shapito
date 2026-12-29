"""Exercise workspace uncertainty through the installed refresh route."""

import json
import unittest

import test_project_map_installed as installed
from test_project_map_trials import git


class InstalledWorkspaceTests(installed.InstalledMapTests):
    def test_deleted_tracked_workspace_blocks_speculative_local_link(self):
        root, _ = self.go_checkout()
        (root / 'app/main.go').write_text('package app\nimport "example.invalid/outer/local"\n')
        (root / 'app/broken.go').write_text('package app\n')
        self.write_source(root, 'local/local.go')
        workspace = root / 'go.work'
        workspace.write_text('go 1.23\nuse (\n .\n ../other\n)\n')
        git(root, 'add', '--', 'go.work', 'local/local.go')
        workspace.unlink()

        host, _, trace = self.launch(root / 'app', cli=True)
        host.assert_success(host.request('GET', host.shell))
        unavailable = json.loads(host.assert_success(host.refresh()))
        self.assertFalse(unavailable['complete'])
        self.assertEqual(unavailable['links'], [])
        self.assertIn(dict(path='go.work', stage='read', reason='source-unavailable'),
                      unavailable['issues'])
        self.assertIn(dict(path='app/main.go', stage='resolve',
                           reason='go-import-configuration-uncertain'), unavailable['issues'])

        workspace.write_text('go 1.23\nuse .\n')
        recovered = json.loads(host.assert_success(host.refresh()))
        self.assert_links(recovered, {('app/main.go', 'local/local.go')})
        self.assert_refresh_commands(trace, root, ['discovery', 'index', 'index'], with_worker=True)


def load_tests(loader, tests, pattern):
    return unittest.TestSuite([
        InstalledWorkspaceTests('test_deleted_tracked_workspace_blocks_speculative_local_link'),
    ])
