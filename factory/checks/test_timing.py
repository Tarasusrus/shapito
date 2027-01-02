"""The time limits grow with the tests of the work."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

FACTORY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FACTORY))
import timing

CHECK = dict(program='command', command='@check', minutes=5)
JUDGE = dict(program='codex', stages={'tests': {}}, minutes=10)


class TimingTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.runs = Path(scratch.name)

    def log(self, run, *events):
        (self.runs / run).mkdir(exist_ok=True)
        with open(self.runs / run / 'journal.jsonl', 'a') as f:
            f.write(''.join(json.dumps(e) + "\n" for e in events))

    def check(self, run, sec, outcome='done', role='check'):
        self.log(run, dict(role=role, event='end', outcome=outcome, sec=sec))

    def test_the_first_check_has_room(self):
        self.assertEqual(timing.limits(self.runs, 'w', 'check-first', CHECK), (16, 900))
        self.assertEqual(timing.limits(self.runs, 'w', 'acceptor', JUDGE)[0], 10)

    def test_limits_follow_the_last_run_of_the_tests(self):
        self.check('w-s1', 278)
        self.check('w-s1-t2-1', 30)
        self.assertEqual(timing.limits(self.runs, 'w-s1-t3-1', 'check', CHECK), (9, 477))  # the part it belongs to
        self.assertEqual(timing.limits(self.runs, 'w-s1-t3-1', 'acceptor', JUDGE), (19, 477))
        self.check('w-s1-t3-1', 30)
        self.assertEqual(timing.limits(self.runs, 'w-s1-t3-1', 'check', CHECK), (6, 300))
        self.log('w-s1-t3-1', dict(role='acceptor', event='receipt', stage='tests', sec=1000))
        self.assertEqual(timing.limits(self.runs, 'w-s1-t3-1', 'check', CHECK), (27, 1560))

    def test_what_did_not_end_measures_nothing(self):
        self.check('w', 600, outcome='broke')
        self.assertIsNone(timing.measured(self.runs, 'w'))

    def test_a_role_that_ran_out_of_time_gets_twice_as_much(self):
        self.log('w', dict(role='acceptor', event='end', outcome='broke', why='the 10 minutes were not enough'))
        self.assertEqual(timing.limits(self.runs, 'w', 'acceptor', JUDGE)[0], 20)
        self.assertEqual(timing.limits(self.runs, 'w', 'coder', JUDGE)[0], 10)
        for _ in range(5):
            self.log('w', dict(role='acceptor', event='end', outcome='broke', why='the 20 minutes were not enough'))
        self.assertEqual(timing.limits(self.runs, 'w', 'acceptor', JUDGE)[0], timing.MOST_MINUTES)

    def test_a_short_failure_or_an_instrument_does_not_shrink_the_limit(self):
        self.check('w', 800)
        self.log('w', dict(role='acceptor', event='receipt', stage='lint', sec=5000))
        self.check('w', 5, outcome='check-failed', role='check-alone')
        self.assertEqual(timing.measured(self.runs, 'w'), 800)

    def test_a_hung_check_measures_nothing_and_gets_one_longer_try(self):
        self.check('w', 100)
        for _ in range(3):
            self.log('w', dict(role='check', event='end', outcome='check-failed', sec=360, why='`x` did not end in 6 minutes.'))
        self.assertEqual(timing.measured(self.runs, 'w'), 100)
        self.assertEqual(timing.limits(self.runs, 'w', 'check', CHECK)[0], 12)

    def test_tests_that_outgrew_the_limit_raise_it(self):
        self.check('w', 100)
        self.log('w', dict(role='coder', event='stage-timeout', stage='tests', sec=300))
        self.assertEqual(timing.limits(self.runs, 'w', 'coder', {**JUDGE, 'minutes': 20})[1], 510)

    def test_one_run_of_the_tests_ends_before_the_role_does(self):
        self.assertEqual(timing.limits(self.runs, 'w', 'acceptor', JUDGE), (10, 540))

    def test_the_tool_stops_the_tests_at_the_limit_of_the_job(self):
        home = self.runs
        (home / 'job.json').write_text(json.dumps({'stage_sec': -29}))  # one second with the grace of the tool
        (home / 'stage').write_text('#!/bin/sh\nsleep 5\n')
        (home / 'stage').chmod(0o755)
        asked = json.dumps({'id': 1, 'method': 'tools/call', 'params': {'name': 'stage', 'arguments': {'name': 'tests'}}})
        done = subprocess.run([sys.executable, FACTORY / 'guest/mcp.py', 'stage'], input=asked + '\n', capture_output=True, text=True, timeout=30,
                              env={**os.environ, 'SHPT_JOB': str(home / 'job.json'), 'PATH': f'{home}:/usr/bin:/bin'})
        self.assertIn('timed out after 1 seconds', done.stdout)

    def test_what_the_agent_runs_leaves_no_compiled_files(self):
        """A compiled file changes the tree under a running stage, and the receipt of the tests is then void."""
        asked = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                            'params': {'name': 'run', 'arguments': {'command': 'echo flag=$PYTHONDONTWRITEBYTECODE'}}})
        clean = {k: v for k, v in os.environ.items() if k != 'PYTHONDONTWRITEBYTECODE'}
        done = subprocess.run([sys.executable, FACTORY / 'guest/mcp.py', 'run'], input=asked + '\n', capture_output=True, text=True, timeout=30, env=clean)
        self.assertIn('flag=1', done.stdout)

    def test_a_file_is_written_into_a_folder_that_is_not_there_yet(self):
        """An author of the other program writes its first draft into a folder nobody made."""
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'shapito-draft' / 'tasks.json'
            asked = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                                'params': {'name': 'write_file', 'arguments': {'path': str(path), 'content': 'x'}}})
            subprocess.run([sys.executable, FACTORY / 'guest/mcp.py', 'write_file'], input=asked + '\n', capture_output=True, text=True, timeout=30)
            self.assertEqual(path.read_text() if path.exists() else None, 'x')

    def test_the_sandbox_gets_the_same_limit(self):
        for name, words in (('step.py', "'stage_sec': stage_sec"), ('step.py', "log('stage-timeout'"), ('guest/stage.py', "get('stage_sec', 300)"),
                            ('guest/stage.py', 'timeouts.jsonl'), ('guest/entry.py', "job['stage_sec'] + 30")):
            self.assertIn(words, (FACTORY / name).read_text(), name)


if __name__ == '__main__':
    unittest.main()
