"""Exercise vendor manifest loss through the installed refresh route."""

import json
import unittest

import test_project_map_installed as installed
from test_project_map_trials import git


class InstalledVendorTests(installed.InstalledMapTests):
    def test_deleted_vendor_manifest_keeps_shadowed_dependency_unresolved(self):
        root = self.scratch / 'vendor checkout'
        root.mkdir()
        git(root, 'init', '--quiet')
        manifest = '# example.com/app/local v1.0.0\n## explicit\nexample.com/app/local\n'
        files = {
            'go.mod': 'module example.com/app\ngo 1.23\nrequire example.com/app/local v1.0.0\n',
            'main.go': ('package app\nimport (\n _ "example.com/app/local"\n'
                        ' _ "example.com/app/ordinary"\n)\n'),
            'local/local.go': 'package local\n',
            'ordinary/ordinary.go': 'package ordinary\n',
            'vendor/modules.txt': manifest,
        }
        for path, source in files.items():
            self.write_source(root, path)
            (root / path).write_text(source, encoding='utf-8')
        git(root, 'add', '--', *files)
        host, _, trace = self.launch(root, cli=True)
        host.assert_success(host.request('GET', host.shell))
        expected = {('main.go', 'ordinary/ordinary.go')}
        initial = json.loads(host.assert_success(host.refresh()))
        self.assert_links(initial, expected)

        (root / 'vendor/modules.txt').unlink()
        unavailable = json.loads(host.assert_success(host.refresh()))
        self.assert_links(unavailable, expected)
        self.assertFalse(unavailable['complete'])
        self.assertIn(dict(path='vendor/modules.txt', stage='read', reason='source-unavailable'),
                      unavailable['issues'])
        self.assertIn(dict(path='main.go', stage='resolve',
                           reason='go-import-configuration-uncertain'), unavailable['issues'])

        (root / 'vendor/modules.txt').write_text(manifest, encoding='utf-8')
        restored = json.loads(host.assert_success(host.refresh()))
        self.assert_links(restored, expected)
        self.assertNotIn('vendor/modules.txt', {issue['path'] for issue in restored['issues']})
        self.assert_refresh_commands(trace, root, ['discovery', 'index', 'index', 'index'],
                                     with_worker=True)


def load_tests(loader, tests, pattern):
    return unittest.TestSuite([
        InstalledVendorTests('test_deleted_vendor_manifest_keeps_shadowed_dependency_unresolved'),
    ])
