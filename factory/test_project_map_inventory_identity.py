"""Guard raw Git folder identity when display decoding is lossy."""

import unittest

from project_map.inventory import folderMap, folderModules


class InventoryIdentityTests(unittest.TestCase):
    def test_display_collision_does_not_merge_git_folders(self):
        raw_paths = [b'\xff/first.go', b'\xfe/second.go']
        facts = [{'rawRelativePath': path, 'relativePath': path.decode('utf-8', 'replace')}
                 for path in raw_paths]
        folders = folderMap(facts)
        self.assertEqual([folder['label'] for folder in folders], ['\ufffd', '\ufffd'])
        self.assertEqual(len({folder['folderKey'] for folder in folders}), 2)
        self.assertCountEqual(
            [folderModules(facts, folder['folderKey']) for folder in folders],
            [[{'relativePath': fact['relativePath'], 'language': 'go'}] for fact in facts],
        )
