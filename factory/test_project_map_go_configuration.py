"""Check conservative resolution with tracked dependency configuration."""

import unittest

from project_map.go_adapter import resolve_go_imports


class GoConfigurationTests(unittest.TestCase):
    def resolve(self, files, unavailable=(), issues=None, *, dependency='example.com/lib',
                replacements=()):
        manifests = {
            b'go.mod': dict(Status='ok', Module='example.com/app',
                            Requirements=[dict(Path=dependency, Version='v1.0.0')],
                            Replacements=replacements),
            b'nested/go.mod': dict(Status='ok', Module='example.com/lib',
                                   Requirements=[], Replacements=[]),
        }
        results = {
            b'main.go': dict(Status='ok', Package='main', Imports=[
                dict(Path='example.com/lib/pkg'), dict(Path='example.com/app/local'),
            ]),
            b'nested/pkg/pkg.go': dict(Status='ok', Package='pkg', Imports=[]),
            b'local/local.go': dict(Status='ok', Package='local', Imports=[]),
        }
        results.update({path: dict(Status='ok', Package='pkg', Imports=[])
                        for path in files if path.endswith(b'.go')})
        if b'go.work' in files:
            manifests[b'go.work'] = dict(Status='ok', Uses=['.'], Replacements=[])
        facts = [dict(rawRelativePath=path, content=None) for path in manifests]
        facts.extend(dict(rawRelativePath=path, content=content) for path, content in files.items()
                     if path not in manifests)
        return resolve_go_imports(facts, results, unavailable, issues=issues,
                                  configuration=manifests)

    def test_vendor_selection_blocks_nested_module_with_same_import_path(self):
        issues = []
        replacements = [dict(Path='example.com/lib', Version='', Destination='./nested', Local=True)]
        self.assertEqual(self.resolve({
            b'vendor/modules.txt': b'# example.com/lib v1.0.0\n## explicit\nexample.com/lib/pkg\n',
            b'vendor/example.com/lib/pkg/pkg.go': b'package pkg\n',
        }, issues=issues, replacements=replacements), [(b'main.go', b'local/local.go')])
        self.assertEqual(issues, [dict(path='main.go', stage='resolve',
                                       reason='go-import-configuration-uncertain')])

    def test_versioned_dependency_does_not_select_a_checkout_without_replacement(self):
        issues = []
        self.assertEqual(self.resolve({}, issues=issues), [(b'main.go', b'local/local.go')])
        self.assertEqual(issues, [dict(path='main.go', stage='resolve',
                                       reason='go-import-configuration-uncertain')])

    def test_unrelated_vendor_package_preserves_ordinary_local_links(self):
        self.assertEqual(self.resolve({
            b'vendor/modules.txt': b'# example.net/other v1.0.0\nexample.net/other/pkg\n',
        }, dependency='example.net/other'),
            [(b'main.go', b'local/local.go'), (b'main.go', b'nested/pkg/pkg.go')])

    def test_unavailable_configuration_blocks_cross_module_guess(self):
        for config, unavailable in (({b'go.work': None}, ()),
                                    ({}, (b'vendor/modules.txt',))):
            with self.subTest(config=config, unavailable=unavailable):
                self.assertEqual(self.resolve(config, unavailable, dependency='example.net/other'),
                                 [(b'main.go', b'local/local.go')])

    def test_unavailable_workspace_blocks_same_module_guess(self):
        issues = []
        self.assertEqual(self.resolve({}, (b'go.work',), issues), [])
        self.assertEqual(issues, [dict(path='main.go', stage='resolve',
                                       reason='go-import-configuration-uncertain')])
