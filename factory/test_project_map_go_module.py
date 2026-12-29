"""Regression checks for the module declaration used to resolve Go imports."""

import unittest

from project_map.go_adapter import resolve_go_imports


class GoModuleDeclarationTests(unittest.TestCase):
    def resolve(self, nested_manifest):
        manifests = {
            b'go.mod': dict(Status='ok', Module='example.invalid/outer',
                            Requirements=[], Replacements=[]),
            b'nested/go.mod': nested_manifest,
        }
        facts = [dict(rawRelativePath=path, content=None) for path in manifests]
        results = {
            b'app.go': dict(Status='ok', Imports=[dict(Path='example.invalid/inner/pkg'),
                                                 dict(Path='example.invalid/outer/nested/pkg')]),
            b'nested/pkg/lib.go': dict(Status='ok', Package='pkg', Imports=[]),
        }
        results[b'app.go']['Package'] = 'app'
        return resolve_go_imports(facts, results, configuration=manifests)

    def test_resolves_nested_module_by_parsed_identity(self):
        self.assertEqual(self.resolve(dict(Status='ok', Module='example.invalid/inner',
                                           Requirements=[], Replacements=[])),
                         [(b'app.go', b'nested/pkg/lib.go')])

    def test_omits_invalid_module_declaration(self):
        self.assertEqual(self.resolve(dict(Status='invalid')), [])
