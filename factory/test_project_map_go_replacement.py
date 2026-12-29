"""Regression checks for replacements in the importing Go module."""

import unittest

from project_map.go_adapter import resolve_go_imports


class GoReplacementTests(unittest.TestCase):
    def resolve(self, replacements):
        manifests = {
            b'go.mod': dict(Status='ok', Module='example.com/app',
                            Requirements=[dict(Path='example.com/lib', Version='v0.0.0')],
                            Replacements=replacements),
            b'nested/go.mod': dict(Status='ok', Module='example.com/lib',
                                   Requirements=[], Replacements=[]),
        }
        facts = [dict(rawRelativePath=path, content=None) for path in manifests]
        results = {
            b'main.go': dict(Status='ok', Package='main', Imports=[
                dict(Path='example.com/lib/pkg'), dict(Path='example.com/app/lib')]),
            b'nested/use.go': dict(Status='ok', Package='lib', Imports=[
                dict(Path='example.com/lib/pkg')]),
            b'nested/pkg/local.go': dict(Status='ok', Package='pkg', Imports=[]),
            b'lib/local.go': dict(Status='ok', Package='lib', Imports=[]),
        }
        return resolve_go_imports(facts, results, configuration=manifests)

    def test_external_replacement_suppresses_only_the_importing_modules_link(self):
        replacements = [dict(Path='example.com/lib', Version='', Destination='../external', Local=True)]
        self.assertEqual(self.resolve(replacements), [
            (b'main.go', b'lib/local.go'), (b'nested/use.go', b'nested/pkg/local.go'),
        ])

    def test_versioned_replacement_does_not_match_partial_path_components(self):
        self.assertEqual(self.resolve([
            dict(Path='example.com/lib', Version='v0.0.0', Destination='example.net/lib', Local=False),
            dict(Path='example.com/app/li', Version='', Destination='../other', Local=True),
        ]), [
            (b'main.go', b'lib/local.go'), (b'nested/use.go', b'nested/pkg/local.go'),
        ])

    def test_local_replacement_can_confirm_the_indexed_package_directory(self):
        replacements = [dict(Path='example.com/lib', Version='', Destination='./nested', Local=True)]
        self.assertEqual(self.resolve(replacements), [
            (b'main.go', b'lib/local.go'), (b'main.go', b'nested/pkg/local.go'),
            (b'nested/use.go', b'nested/pkg/local.go'),
        ])
