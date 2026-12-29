"""Resolve tracked Go packages under module paths without a domain."""

import unittest

from project_map.go_adapter import resolve_go_imports


class GoDotlessModuleTests(unittest.TestCase):
    def test_resolves_local_paths_without_masking_standard_library_imports(self):
        for module in ('localmap', 'net'):
            with self.subTest(module=module):
                facts = [dict(rawRelativePath=b'go.mod', content=None)]
                manifests = {b'go.mod': dict(Status='ok', Module=module,
                                             Requirements=[], Replacements=[])}
                results = {
                    b'app/main.go': dict(Status='ok', Package='app', Imports=[
                        dict(Path=f'{module}/lib'), dict(Path='net/http'),
                    ]),
                    b'lib/lib.go': dict(Status='ok', Package='lib', Imports=[]),
                    b'http/http.go': dict(Status='ok', Package='http', Imports=[]),
                }
                self.assertEqual(resolve_go_imports(facts, results, configuration=manifests),
                                 [(b'app/main.go', b'lib/lib.go')])
