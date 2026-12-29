"""Check the boundary between the installed manifest parser and the resolver."""

import json
import unittest

from project_map.go_adapter import resolve_go_imports
import test_project_map_installed as installed


def module_facts(name, requirement=None):
    return dict(Status='ok', Module=name, Uses=[], Replacements=[], Requirements=(
        [dict(Path=requirement, Version='v1.0.0')] if requirement else []))


class GoManifestFactsTests(unittest.TestCase):
    def test_manifest_bytes_cannot_substitute_for_worker_facts(self):
        facts = [dict(rawRelativePath=b'go.mod',
                      content=b'module example.com/app\nmadeup value\n')]
        results = {
            b'main.go': dict(Status='ok', Package='main', Imports=[dict(Path='example.com/app/lib')]),
            b'lib/lib.go': dict(Status='ok', Package='lib', Imports=[]),
        }
        self.assertEqual(resolve_go_imports(facts, results), [])

    def test_confirmed_edges_depend_on_structured_module_and_workspace_facts(self):
        facts = [dict(rawRelativePath=path, content=content) for path, content in {
            b'go.mod': b'module ignored.invalid/root\n',
            b'nested/go.mod': b'module ignored.invalid/nested\n',
            b'vendor/modules.txt': b'example.com/lib/pkg\n',
        }.items()]
        results = {
            b'main.go': dict(Status='ok', Package='main', Imports=[
                dict(Path='example.com/app/local'), dict(Path='example.com/lib/pkg'),
            ]),
            b'local/local.go': dict(Status='ok', Package='local', Imports=[]),
            b'nested/pkg/pkg.go': dict(Status='ok', Package='pkg', Imports=[]),
        }
        ordinary = [(b'main.go', b'local/local.go')]
        both = ordinary + [(b'main.go', b'nested/pkg/pkg.go')]
        for manifest, requirement, unreadable_workspace, expected in (
            (b'example.com/lib/pkg\n', None, False, ordinary),
            (b'example.net/other/pkg\n', 'example.com/lib', False, ordinary),
            (b'example.net/other/pkg\n', 'example.net/other', False, both),
            (b'example.net/other/pkg\n', 'example.net/other', True, []),
        ):
            with self.subTest(manifest=manifest, requirement=requirement,
                              unreadable_workspace=unreadable_workspace):
                facts[-1]['content'] = manifest
                configuration = {
                    b'go.mod': module_facts('example.com/app', requirement),
                    b'nested/go.mod': module_facts('example.com/lib'),
                }
                unavailable = (b'go.work',) if unreadable_workspace else ()
                issues = []
                self.assertEqual(resolve_go_imports(facts, results, unavailable,
                                                    configuration=configuration, issues=issues),
                                 expected)
                self.assertEqual(issues, [] if expected == both else [dict(
                    path='main.go', stage='resolve', reason='go-import-configuration-uncertain')])


class InstalledManifestTests(installed.InstalledMapTests):
    def test_unknown_module_directive_blocks_nested_links_until_fixed(self):
        root, sources = self.go_checkout()
        (root / 'app/broken.go').write_text('package app\n')
        manifest = root / 'nested/go.mod'
        manifest.write_text(sources['nested/go.mod'] + 'madeup PRIVATE_MANIFEST_MARKER\n')
        host, _, trace = self.launch(root / 'app', cli=True)
        host.assert_success(host.request('GET', host.shell))
        invalid = json.loads(host.assert_success(host.refresh()))
        self.assert_links(invalid, set())
        self.assertFalse(invalid['complete'])
        self.assertIn(dict(path='nested/go.mod', stage='parse', reason='invalid-module'),
                      invalid['issues'])
        self.assertNotIn('PRIVATE_MANIFEST_MARKER', json.dumps(invalid))

        manifest.write_text(sources['nested/go.mod'])
        repaired = json.loads(host.assert_success(host.refresh()))
        self.assertTrue(repaired['complete'])
        self.assert_links(repaired, {('app/main.go', 'nested/pkg/a.go'),
                                     ('app/main.go', 'nested/pkg/b.go'),
                                     ('nested/pkg/a.go', 'nested/pkg/b.go')})
        self.assert_refresh_commands(trace, root, ['discovery', 'index', 'index'], with_worker=True)


def load_tests(loader, tests, pattern):
    return unittest.TestSuite([
        loader.loadTestsFromTestCase(GoManifestFactsTests),
        InstalledManifestTests('test_unknown_module_directive_blocks_nested_links_until_fixed'),
    ])
