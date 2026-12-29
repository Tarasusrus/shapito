"""Check local package resolution under tracked Go workspaces."""

import unittest

from project_map.go_adapter import resolve_go_imports


class GoWorkspaceTests(unittest.TestCase):
    def resolve(self, uses):
        manifests = {
            b'go.mod': dict(Status='ok', Module='example.com/app',
                            Requirements=[], Replacements=[]),
            b'go.work': dict(Status='ok', Uses=uses, Replacements=[]),
        }
        facts = [dict(rawRelativePath=path, content=None) for path in manifests]
        results = {
            b'main.go': dict(Status='ok', Package='main',
                            Imports=[dict(Path='example.com/app/local')]),
            b'local/local.go': dict(Status='ok', Package='local', Imports=[]),
        }
        issues = []
        return resolve_go_imports(facts, results, issues=issues, configuration=manifests), issues

    def test_unavailable_workspace_member_can_shadow_same_module_package(self):
        self.assertEqual(self.resolve(['.', '../other']),
                         ([], [dict(path='main.go', stage='resolve',
                                    reason='go-import-configuration-uncertain')]))

    def test_single_module_workspace_preserves_local_package(self):
        self.assertEqual(self.resolve(['.']),
                         ([(b'main.go', b'local/local.go')], []))
