"""Check what the report counts and what it writes, on a made-up run."""

import json
import logging
from pathlib import Path
import subprocess
import tempfile
import unittest

import map_report


def write_run(root, name, events):
    run = Path(root) / name
    for event in events:
        if event.get('event') == 'start':
            (run / event['run']).mkdir(parents=True)
            (run / event['run'] / 'record.txt').write_bytes(b'12345')
    (run / 'journal.jsonl').write_text(''.join(json.dumps(event) + '\n' for event in events))
    return run


def start(at, role, program='codex'):
    return dict(event='start', at=at, role=role, program=program, run=f'{role}-{at}')


class MapReportTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name

    def test_totals_come_from_the_run_and_its_parts_only(self):
        run = write_run(self.root, 'job-1', [
            start(100, 'coder'),
            dict(event='end', at=130, role='coder', outcome='done', sec=30,
                 usage={'in': 7, 'out': 2, 'final': True}),
            start(140, 'checks', program='command')])
        write_run(self.root, 'job-1-s1', [start(200, 'judge')])
        write_run(self.root, 'job-10', [start(900, 'stranger')])
        sessions, timestamps = map_report.read_sessions(run)
        self.assertEqual([(s['role'], s['outcome']) for s in sessions],
                         [('coder', 'done'), ('judge', 'no-end')])
        self.assertEqual(map_report.measured_session_totals(sessions, timestamps), dict(
            work=30, elapsed=100, input=7, output=2, bytes=10, sessions=2, roles=2,
            tokenCoverage=1, secondsCoverage=1))

    def test_unreadable_line_does_not_lose_the_rest(self):
        run = write_run(self.root, 'job', [start(1, 'coder')])
        with (run / 'journal.jsonl').open('a') as journal:
            journal.write('{broken\n' + json.dumps(dict(event='end', at=3, role='coder', sec=2)) + '\n')
        with self.assertLogs(level=logging.WARNING):
            sessions, _ = map_report.read_sessions(run)
        self.assertEqual(sessions[0]['seconds'], 2)

    def test_interrupted_session_keeps_its_tokens(self):
        usage = {'in': 5, 'out': 1, 'final': False}
        run = write_run(self.root, 'job', [
            start(1, 'coder'), dict(event='lost', at=50, role='coder', run='coder-1', usage=usage),
            start(51, 'coder'), dict(event='end', at=60, role='coder', outcome='done', sec=9,
                                     usage={'in': 3, 'out': 1, 'final': True})])
        sessions, _ = map_report.read_sessions(run)
        self.assertEqual([s['outcome'] for s in sessions], ['lost', 'done'])
        self.assertEqual(map_report.input_tokens(sessions), 8)

    def test_wrong_run_path_is_an_error(self):
        with self.assertRaises(SystemExit):
            map_report.read_sessions(Path(self.root) / 'typo')

    def test_uncommitted_changes_are_named(self):
        git = ['git', '-C', self.root, '-c', 'user.name=o', '-c', 'user.email=o@o']
        source = Path(self.root) / 'a.py'
        source.write_text('1')
        for command in (['init', '-q'], ['add', '.'], ['commit', '-qm', 'one']):
            subprocess.run(git + command, check=True)
        self.assertNotIn('с правками', map_report.describe_revision(self.root))
        source.write_text('22')
        self.assertIn('с правками', map_report.describe_revision(self.root))

    def test_links_inside_one_group_are_not_drawn_between_groups(self):
        groups = {'a': [{'relativePath': 'a/1.go'}, {'relativePath': 'a/2.go'}],
                  'b': [{'relativePath': 'b/1.go'}]}
        links = [dict(source='a/1.go', target='a/2.go'), dict(source='a/1.go', target='b/1.go'),
                 dict(source='a/2.go', target='b/1.go')]
        self.assertEqual(map_report.group_links(links, groups), [dict(source='a', target='b', value=2)])


if __name__ == '__main__':
    unittest.main()
