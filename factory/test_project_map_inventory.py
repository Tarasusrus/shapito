"""Independent project map calculations on known repository facts."""

import unittest


def fact(path, first_line='', executable=False):
    return dict(relativePath=path, rawRelativePath=path.encode(),
                firstLine=first_line, executable=executable)


class InventoryTests(unittest.TestCase):
    def setUp(self):
        try:
            from project_map import inventory
        except ImportError as error:
            if error.name not in ('project_map', 'project_map.inventory'):
                raise
            self.fail('The project map inventory is missing')
        self.inventory = inventory

    def test_classify_source(self):
        cases = [
            (fact('main.go'), 'go'),
            (fact('src/module.py'), 'python'),
            (fact('ops/run.sh'), 'shell'),
            (fact('ops/refresh', '#!/usr/bin/env bash', True), 'shell'),
            (fact('ops/tool', '#!/usr/bin/env python', True), None),
            (fact('manual.txt', '#!/bin/sh', True), None),
            (fact('README'), None),
        ]
        for source, expected in cases:
            with self.subTest(path=source['relativePath']):
                self.assertEqual(self.inventory.classifySource(source), expected)

    def test_is_test_source(self):
        cases = {
            'go': [('pkg/value_test.go', True), ('tests/value.go', False)],
            'python': [('tests/nested/helpers.py', True), ('pkg/test_feature.py', True),
                       ('pkg/conftest_local.py', True), ('pkg/tests/helpers.py', False),
                       ('pkg/contest.py', False)],
            'shell': [('tests/helper.sh', True), ('ops/test_refresh.sh', True),
                      ('ops/test_refresh', True), ('ops/latest_refresh.sh', False)],
        }
        for language, files in cases.items():
            for path, expected in files:
                with self.subTest(path=path):
                    self.assertIs(self.inventory.isTestSource(path, language), expected)

    def test_folder_map_and_modules_use_only_production_and_distinct_root_key(self):
        facts = [fact('z-go/run.go'), fact('arbitrary/z.sh'), fact('root.py'),
                 fact('arbitrary/test_helper.py'), fact('(корень)/actual.go'),
                 fact('qa/worker_test.go'), fact('arbitrary/nested/a.py'),
                 fact('ignored/readme.txt')]
        folders = self.inventory.folderMap(facts)
        self.assertEqual(folders, self.inventory.folderMap(list(reversed(facts))))
        self.assertCountEqual([folder['label'] for folder in folders],
                              ['(корень)', '(корень)', 'arbitrary', 'z-go'])
        self.assertEqual(len({folder['folderKey'] for folder in folders}), len(folders))
        expected = {
            ('root.py',): ('(корень)', ['python']),
            ('(корень)/actual.go',): ('(корень)', ['go']),
            ('arbitrary/nested/a.py', 'arbitrary/z.sh'): ('arbitrary', ['python', 'shell']),
            ('z-go/run.go',): ('z-go', ['go']),
        }
        for folder in folders:
            with self.subTest(folder=folder['folderKey']):
                modules = folder['modules']
                self.assertEqual(self.inventory.folderModules(facts, folder['folderKey']), modules)
                self.assertEqual(self.inventory.folderModules(list(reversed(facts)),
                                                              folder['folderKey']), modules)
                paths = tuple(module['relativePath'] for module in modules)
                self.assertIn(paths, expected)
                self.assertEqual((folder['label'], [module['language'] for module in modules]),
                                 expected.pop(paths))
        self.assertFalse(expected)
        self.assertEqual(self.inventory.folderMap([]), [])
