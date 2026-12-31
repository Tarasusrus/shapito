"""Check which file an import of Python leads to."""

import unittest

from project_map.python_links import resolve_python_imports


class PythonLinksTests(unittest.TestCase):
    def links(self, **files):
        contents = {name.replace('__', '/').replace('INIT', '__init__').encode() + b'.py': text.encode()
                    for name, text in files.items()}
        links, broken = resolve_python_imports(contents)
        self.assertEqual(broken, [])
        return {(source.decode(), target.decode()) for source, target in links}

    def test_a_script_finds_its_neighbour_and_the_folder_above(self):
        self.assertEqual(self.links(tool__run='import place, sub.deep', tool__place='', tool__sub__deep='import place'),
                         {('tool/run.py', 'tool/place.py'), ('tool/run.py', 'tool/sub/deep.py'),
                          ('tool/sub/deep.py', 'tool/place.py')})

    def test_the_nearest_module_wins(self):
        self.assertEqual(self.links(a__run='import x', a__x='', x=''), {('a/run.py', 'a/x.py')})

    def test_a_name_from_a_package_leads_to_its_file_or_to_the_package(self):
        package = dict(p__INIT='value = 1', p__part='')
        self.assertEqual(self.links(run='from p import part', **package), {('run.py', 'p/part.py')})
        self.assertEqual(self.links(run='from p import value', **package), {('run.py', 'p/__init__.py')})
        self.assertEqual(self.links(run='from p import part, value', **package),
                         {('run.py', 'p/part.py'), ('run.py', 'p/__init__.py')})
        self.assertEqual(self.links(run='from p.part import f', **package), {('run.py', 'p/part.py')})

    def test_dots_go_up_and_do_not_look_elsewhere(self):
        self.assertEqual(self.links(a__b__run='from . import near\nfrom ..far import f\nfrom .lost import g',
                                    a__b__near='', a__far='', lost=''),
                         {('a/b/run.py', 'a/b/near.py'), ('a/b/run.py', 'a/far.py')})

    def test_src_folder_is_searched_after_the_root(self):
        self.assertEqual(self.links(run='import x', x='', src__x=''), {('run.py', 'x.py')})
        self.assertEqual(self.links(jobs__run='import app.core', src__app__core=''), {('jobs/run.py', 'src/app/core.py')})

    def test_standard_library_itself_and_unknown_names_give_no_link(self):
        self.assertEqual(self.links(json='', run='import json, os.path, requests, run'), set())

    def test_files_that_cannot_be_parsed_are_named_and_the_rest_is_linked(self):
        links, broken = resolve_python_imports({b'a.py': b'import b', b'b.py': b'def (', b'c.py': b'\0'})
        self.assertEqual(links, [(b'a.py', b'b.py')])
        self.assertEqual(broken, [b'b.py', b'c.py'])


if __name__ == '__main__':
    unittest.main()
