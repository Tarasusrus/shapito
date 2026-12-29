"""Exercise the review budget and local delivery without model calls."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

FACTORY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FACTORY))
import review


def finding(identifier, severity):
    return dict(id=identifier, criterion_id='AC-1', kind='defect', severity=severity,
                title='Finding ' + identifier, impact='Observed effect.',
                reproduction=dict(steps='Run the fixture.', expected='Expected.', actual='Other.'))


def answer(*findings, verdict='reject'):
    return dict(verdict=verdict, receipt='test-receipt',
                criteria=[dict(id='AC-1', status='failed', evidence='Observed effect.')],
                findings=list(findings), owner='Review summary.')


class ReviewTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name)
        self.run_dir = self.home / 'runs' / 'sample'
        self.run_dir.mkdir(parents=True)
        self.env = {**os.environ, 'SHAPITO_HOME': str(self.home),
                    'GIT_AUTHOR_NAME': 'Owner', 'GIT_AUTHOR_EMAIL': 'o@example.invalid',
                    'GIT_COMMITTER_NAME': 'Owner', 'GIT_COMMITTER_EMAIL': 'o@example.invalid'}

    def git(self, path, *args):
        return subprocess.check_output(['git', '-C', path, *args], text=True, env=self.env).strip()

    def script(self, name, *args):
        return subprocess.run([sys.executable, FACTORY / name, 'sample', *args],
                              env=self.env, capture_output=True, text=True)

    def checkout(self):
        self.owner = self.home / 'owner'
        self.owner.mkdir()
        self.git(self.owner, 'init', '-q')
        self.git(self.owner, 'commit', '--allow-empty', '-qm', 'base')
        self.base = self.git(self.owner, 'rev-parse', 'HEAD')
        self.project = self.run_dir / 'project'
        self.git(self.owner, 'clone', '-q', str(self.owner), str(self.project))
        for name, value in {
            'project-path': str(self.owner), 'base': self.base,
            'order.json': json.dumps({'order': {'path': 'task', 'task': 'Test the review limit'}}),
        }.items():
            (self.run_dir / name).write_text(value)

    def version(self, value):
        (self.project / 'result').write_text(value)
        self.git(self.project, 'add', 'result')
        self.git(self.project, 'commit', '-qm', value)
        return self.git(self.project, 'rev-parse', 'HEAD')

    def verdict(self, version, outcome):
        (self.run_dir / 'verdict').write_text(json.dumps(dict(version=version, verdict=outcome)))

    def record(self, version, *findings, verdict='reject'):
        reply = answer(*findings, verdict=verdict)
        self.assertEqual(review.validate(reply), '')
        completed, _ = review.counts(self.run_dir)
        entry = review.record(self.run_dir, reply, version, 'review', completed + 1)
        self.verdict(version, verdict)
        return entry

    def test_journal_defers_noncritical_and_keeps_stable_ids(self):
        minor = [finding(str(i), 'minor') for i in range(298)]
        a, b = finding('A', 'critical'), finding('B', 'critical')
        self.record('one', a, b, *minor)
        self.assertEqual([row['id'] for row in review.blockers(review.history(self.run_dir)[0])], ['A', 'B'])
        review.journal(self.run_dir)
        self.assertEqual(len(list(review.rows(self.run_dir / 'remarks.jsonl'))), 298)
        self.record('two', b, minor[0])
        self.record('three', b)
        review.journal(self.run_dir, include_blockers=True)
        rows = list(review.rows(self.run_dir / 'remarks.jsonl'))
        self.assertEqual(len(rows), 299)
        self.assertNotIn('A', {row['id'] for row in rows})
        self.assertEqual(rows[-1]['version'], 'three')
        self.assertEqual(rows[-1]['id'], 'B')

    def test_reject_requires_critical_defect_and_reproduction(self):
        self.assertTrue(review.validate(answer(finding('A', 'minor'))))
        self.assertTrue(review.validate(answer(finding('A', 'critical'), verdict='accept')))
        self.assertTrue(review.validate(answer({**finding('A', 'critical'), 'reproduction': None})))
        self.assertEqual(review.validate(answer(finding('A', 'minor'), verdict='accept')), '')

    def test_third_return_delivers_locally_and_retry_starts_no_model(self):
        self.checkout()
        versions = [self.version(value) for value in ('first', 'second', 'third')]
        for version in versions:
            self.record(version, finding('F', 'critical'))
        for role in ('coder', 'acceptor'):
            retry = self.script('step.py', role, 'Retry the same task')
            self.assertEqual(retry.returncode, 0, retry.stderr)
            self.assertEqual(json.loads(retry.stdout)['outcome'], 'review-limit')
        events = list(review.rows(self.run_dir / 'journal.jsonl'))
        self.assertFalse(any(e['event'] == 'start' for e in events))
        gate = self.script('merge.py', 'gate')
        self.assertEqual(gate.returncode, 0, gate.stderr)
        self.assertEqual((self.run_dir / 'review-limit').read_text(), versions[-1])
        result = self.script('merge.py', 'deliver')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git(self.owner, 'show', 'shapito/sample:result'), 'third')
        self.assertEqual(self.git(self.owner, 'rev-parse', 'HEAD'), self.base)
        self.assertEqual(json.loads((self.run_dir / 'verdict').read_text())['verdict'], 'reject')

    def test_failed_repair_keeps_last_checked_version_and_binds_gate_to_head(self):
        self.checkout()
        green = self.version('checked')
        self.record(green, finding('F', 'critical'))
        broken = self.version('failed tests')
        (self.run_dir / 'verdict').unlink()
        review.write_rows(self.run_dir / 'journal.jsonl', [
            dict(role='coder', event='start', repair=1),
            dict(role='coder', event='start', repair=2),
        ])
        gate = self.script('merge.py', 'gate')
        self.assertEqual(gate.returncode, 0, gate.stderr)
        self.assertEqual((self.run_dir / 'approved-version').read_text(), green)
        self.version('moved after gate')
        result = self.script('merge.py', 'deliver')
        self.assertIn('changed after the gate', result.stderr)
        self.assertNotEqual(result.returncode, 0)
        self.git(self.project, 'checkout', '-q', '--detach', broken)
        result = self.script('merge.py', 'deliver')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git(self.owner, 'show', 'shapito/sample:result'), 'checked')

    def test_legacy_reviews_count_without_counting_new_events_twice(self):
        review.write_rows(self.run_dir / 'journal.jsonl', [
            dict(role='acceptor', event='end', outcome='done', version='old'),
            dict(role='acceptor', event='end', outcome='done', version='new', review_round=2),
            dict(role='check', event='end', outcome='done', version='new'),
        ])
        self.assertEqual(self.record('new', finding('F', 'critical'))['round'], 2)
        self.assertEqual(review.counts(self.run_dir), (2, 0))
        self.assertFalse(review.exhausted(self.run_dir))

    def test_failed_model_calls_still_use_the_review_budget(self):
        self.checkout()
        review.write_rows(self.run_dir / 'journal.jsonl', [
            dict(role='acceptor', event='start', run=f'review-{i}') for i in range(3)
        ])
        retry = self.script('step.py', 'acceptor', 'Do not call a fourth model')
        self.assertEqual(json.loads(retry.stdout)['outcome'], 'review-limit')
        self.assertEqual(review.counts(self.run_dir), (3, 0))
        self.assertFalse((self.run_dir / 'delivered').exists())

    def test_undecided_at_the_limit_is_not_auto_delivered(self):
        self.checkout()
        version = self.version('checked')
        self.record(version, finding('F', 'critical'))
        self.record(version, finding('F', 'critical'))
        self.record(version, verdict='undecided')
        self.assertNotEqual(self.script('merge.py', 'gate').returncode, 0)
        self.assertFalse((self.run_dir / 'review-limit').exists())

    def test_owner_return_at_the_limit_stops_local_delivery(self):
        self.checkout()
        version = self.version('checked')
        self.record(version, finding('F', 'critical'))
        self.record(version, finding('F', 'critical'))
        self.record(version, verdict='accept')
        self.assertEqual(self.script('merge.py', 'gate').returncode, 0)
        self.env['DAG_PUSHBACK'] = json.dumps({'iteration': 1, 'inputs': {'why': 'Do a separate fix'}})
        self.assertEqual(self.script('said.py').returncode, 0)
        blocked = self.script('merge.py', 'deliver')
        self.assertIn('owner returned', blocked.stderr)
        self.assertFalse((self.run_dir / 'delivered').exists())

    def test_reused_id_cannot_erase_an_unrelated_remark(self):
        first = finding('F', 'minor')
        another = {**first, 'title': 'Different finding'}
        self.record('one', first, verdict='accept')
        self.record('two', another, verdict='accept')
        review.journal(self.run_dir)
        self.assertEqual(len(list(review.rows(self.run_dir / 'remarks.jsonl'))), 2)


if __name__ == '__main__':
    unittest.main()
