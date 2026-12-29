"""Regression check for local Go packages that collide with the standard library."""

import unittest

from project_map.go_adapter import resolve_go_imports


class GoStandardLibraryCollisionTests(unittest.TestCase):
    def test_standard_library_paths_do_not_link_to_local_packages(self):
        for module, target, imported in (
            ('slices', b'slices.go', 'slices'),
            ('net', b'http/http.go', 'net/http'),
        ):
            with self.subTest(imported=imported):
                facts = [dict(rawRelativePath=b'go.mod', content=None)]
                manifests = {b'go.mod': dict(Status='ok', Module=module,
                                             Requirements=[], Replacements=[])}
                results = {
                    b'cmd/main.go': {'Status': 'ok', 'Package': 'main',
                                     'Imports': [{'Path': imported, 'Line': 2}]},
                    target: {'Status': 'ok', 'Package': imported.rsplit('/', 1)[-1],
                             'Imports': []},
                }
                self.assertEqual(resolve_go_imports(facts, results, configuration=manifests), [])
