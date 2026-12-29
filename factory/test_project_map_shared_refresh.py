"""Verify that the HTTP refresh shares source classification across its views."""

from collections import Counter
import json
import unittest
from unittest.mock import patch

import test_project_map_http as http_tests


OBSERVE_CLASSIFICATION = '''
from project_map import inventory

classify_source = inventory.classifySource


def traced_classify_source(fact):
    observe(['classify', fact['relativePath']])
    return classify_source(fact)


inventory.classifySource = traced_classify_source
'''


class SharedRefreshTests(unittest.TestCase):
    def test_refresh_classifies_each_source_once_for_all_views(self):
        host = http_tests.MapHTTPTests()
        self.addCleanup(host.doCleanups)
        host.setUp()
        test_path = 'tests/test_refresh.py'
        host.add_source(host.selected, test_path)
        launch = http_tests.OBSERVE_HOST.replace(
            'runpy.run_path(server,', OBSERVE_CLASSIFICATION + '\nrunpy.run_path(server,', 1)
        with patch.object(http_tests, 'OBSERVE_HOST', launch):
            host.start()

        for _ in range(2):
            before = len(host.events())
            snapshot = json.loads(host.assert_success(host.refresh()))
            self.assertEqual(snapshot['testCount'], 1)
            paths = Counter(event[1] for event in host.events()[before:]
                            if event[0] == 'classify')
            self.assertEqual(paths, Counter(['selected-module.go', test_path]))
