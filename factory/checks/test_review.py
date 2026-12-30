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

TIMES = dict(introduced='works', exposed='unreachable', existing='fails the same way', unknown='does not start')


def finding(identifier, severity, origin='introduced', criterion='AC-1'):
    return dict(id=identifier, criterion_id=criterion, kind='defect', severity=severity, origin=origin,
                base_result='On base: ' + TIMES[origin], title='Finding ' + identifier, impact='Observed effect.',
                reproduction=dict(steps='Run the fixture.', expected='Expected.', actual='Other.'),
                owner_note='Заметка ' + identifier)


def answer(*findings, verdict='reject', status='failed'):
    return dict(verdict=verdict, receipt='test-receipt',
                criteria=[dict(id='AC-1', status=status, evidence='Observed effect.')],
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

    def record(self, version, *findings, verdict='reject', status='failed'):
        reply = answer(*findings, verdict=verdict, status=status)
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

    def test_verdict_follows_origin_and_criterion(self):
        for origin, criterion, status, right in (
            ('introduced', None, 'met', 'reject'), ('exposed', None, 'met', 'reject'),
            ('existing', None, 'met', 'accept undecided'), ('existing', 'AC-1', 'met', 'accept undecided'),
            ('existing', 'AC-1', 'failed', 'reject'), ('existing', None, 'failed', 'accept undecided'),
            ('unknown', None, 'met', 'undecided'), ('unknown', 'AC-1', 'failed', 'reject'),
        ):
            case = finding('F', 'critical', origin, criterion)
            passed = [v for v in ('accept', 'reject', 'undecided')
                      if not review.validate(answer(case, verdict=v, status=status))]
            self.assertEqual(passed, right.split(), (origin, criterion, status))

    def test_new_defect_beside_an_old_one_returns_only_the_new_one(self):
        reply = answer(finding('OLD', 'critical', 'existing', None), finding('NEW', 'critical'))
        self.assertEqual(review.validate(reply), '')
        self.assertEqual([row['id'] for row in review.blockers(reply)], ['NEW'])

    def test_origin_needs_its_evidence(self):
        old = finding('F', 'critical', 'existing', None)
        for change in (dict(origin=None), dict(origin='old'), dict(base_result=None), dict(base_result=' '),
                       dict(owner_note=None), dict(owner_note='')):
            self.assertTrue(review.validate(answer({**old, **change}, verdict='accept')), change)
        self.assertTrue(review.validate(answer({k: v for k, v in old.items() if k != 'origin'}, verdict='accept')))
        minor = {**finding('F', 'minor', 'unknown'), 'base_result': None, 'owner_note': None}
        self.assertEqual(review.validate(answer(minor, verdict='accept')), '')
        self.assertTrue(review.validate(answer({**minor, 'origin': None}, verdict='accept')))
        idea = {**minor, 'kind': 'suggestion', 'severity': None, 'reproduction': None}
        self.assertTrue(review.validate(answer(idea, verdict='accept')))
        self.assertEqual(review.validate(answer({**idea, 'origin': None}, verdict='accept')), '')

    def test_schema_asks_for_what_the_check_demands(self):
        schema = json.loads((FACTORY / 'guest/review.schema.json').read_text())['properties']['findings']['items']
        self.assertEqual(set(schema['required']), set(schema['properties']))
        self.assertEqual(set(schema['required']), set(finding('F', 'critical')))
        self.assertEqual(set(schema['properties']['origin']['enum']), review.ORIGINS | {None})

    def test_old_records_without_origin_still_block(self):
        old = {k: v for k, v in finding('F', 'critical').items() if k not in ('origin', 'base_result', 'owner_note')}
        review.write_rows(self.run_dir / 'reviews.jsonl', [{**answer(old, status='met'), 'version': 'v', 'round': 1}])
        entry, = review.history(self.run_dir)
        self.assertEqual(review.blockers(entry), [old])
        self.assertEqual(review.spared([entry]), [])
        self.assertIn('Finding F', review.describe([old]))

    def test_old_defect_is_kept_until_it_blocks(self):
        old = finding('F', 'critical', 'existing', None)
        self.record('one', old, verdict='accept', status='met')
        self.record('two', verdict='accept', status='met')
        self.assertEqual(review.spared(review.history(self.run_dir)), [old])
        review.journal(self.run_dir)
        self.assertEqual([row['id'] for row in review.rows(self.run_dir / 'remarks.jsonl')], ['F'])
        self.record('three', finding('F', 'critical', 'introduced'))
        self.assertEqual(review.spared(review.history(self.run_dir)), [])
        review.journal(self.run_dir)
        self.assertEqual(list(review.rows(self.run_dir / 'remarks.jsonl')), [])

    def test_owner_sees_old_defects_of_the_run_and_its_tasks(self):
        task = self.run_dir.parent / 'sample-t1-1'
        task.mkdir()
        entry = answer(finding('B', 'critical', 'unknown', None), verdict='undecided', status='met')
        review.record(task, entry, 'v', 'review', 1)
        self.assertIn('не понял, старые они или новые:\n- Заметка B\n', self.shown())
        # the review of the whole part has the last word
        self.record('one', finding('A', 'critical', 'existing', None), finding('N', 'critical'),
                    finding('M', 'minor', 'existing'))
        shown = self.shown()
        self.assertIn('счёл старыми. Работу из-за них не возвращали:\n- Заметка A\n', shown)
        for hidden in ('Заметка B', 'Заметка N', 'Заметка M'):
            self.assertNotIn(hidden, shown)

    def shown(self):
        # ask.py is a program: only its function is run here
        source = (FACTORY / 'ask.py').read_text()
        body = source[source.index('def older(run):'):source.index('def remarks(run):')]
        shown = subprocess.run([sys.executable, '-c', 'import place, review\n' + body + "older('sample')"],
                               cwd=FACTORY, env={**self.env, 'PYTHONPATH': str(FACTORY)}, capture_output=True, text=True)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        return shown.stdout

    def test_last_word_about_a_finding_counts(self):
        self.record('one', finding('F', 'critical', 'existing', None), verdict='accept', status='met')
        later = {**finding('F', 'critical', 'existing'), 'title': 'Said in other words'}
        self.record('two', later, verdict='accept', status='met')
        self.assertEqual(review.spared(review.history(self.run_dir)), [later])

    def test_unclear_origin_at_the_limit_is_saved_with_its_finding(self):
        self.checkout()
        version = self.version('checked')
        for _ in range(3):
            self.record(version, finding('F', 'critical', 'unknown', None), verdict='undecided', status='met')
        gate = self.script('merge.py', 'gate')
        self.assertEqual(gate.returncode, 0, gate.stderr)
        self.assertEqual([row['id'] for row in review.rows(self.run_dir / 'remarks.jsonl')], ['F'])
        self.assertEqual(self.script('merge.py', 'deliver').returncode, 0)
        self.assertEqual(self.git(self.owner, 'show', 'shapito/sample:result'), 'checked')

    def test_unclear_origin_at_the_limit_is_for_the_owner_where_one_is_asked(self):
        self.checkout()
        version = self.version('checked')
        (self.run_dir / 'order.json').write_text(json.dumps({'order': {'path': 'normal', 'task': 'x'}}))
        for _ in range(3):
            self.record(version, finding('F', 'critical', 'unknown', None), verdict='undecided', status='met')
        self.script('merge.py', 'gate')
        self.assertFalse((self.run_dir / 'review-limit').exists())

    def test_unclear_defect_the_next_review_no_longer_sees_is_closed(self):
        self.record('one', finding('F', 'critical', 'unknown', None), finding('O', 'critical', 'existing', None),
                    verdict='undecided', status='met')
        self.record('two', verdict='accept', status='met')
        self.assertEqual([row['id'] for row in review.spared(review.history(self.run_dir))], ['O'])
        review.journal(self.run_dir)
        self.assertEqual([row['id'] for row in review.rows(self.run_dir / 'remarks.jsonl')], ['O'])

    def test_reused_id_of_a_remark_does_not_hide_an_old_critical_defect(self):
        old = finding('F', 'critical', 'existing', None)
        self.record('one', old, verdict='accept', status='met')
        self.record('two', {**finding('F', 'minor'), 'title': 'A typo'}, verdict='accept', status='met')
        self.assertEqual(review.spared(review.history(self.run_dir)), [old])

    def test_repeat_review_shows_the_door_the_words_the_owner_agreed_to(self):
        self.checkout()
        self.record(self.version('checked'), finding('F', 'critical'))
        binary = self.home / 'bin' / 'shapito'
        binary.parent.mkdir()
        binary.write_text(f'''#!{sys.executable}
import json, pathlib, sys
text = pathlib.Path(sys.argv[-1]).read_text()
print(json.dumps(dict(id='P', revision=1, body=text.split('---\\n', 2)[-1])))
''')
        binary.chmod(0o755)
        # the door is replaced: it says what it was asked and lets no model start
        code = '''
import runpy, sys, order
def need(run, path=None, task=None):
    print('DOOR', repr(task))
    raise SystemExit(9)
order.need = need
sys.argv = ['step.py', 'sample', 'acceptor', 'AGREED WORDS']
runpy.run_path('step.py', run_name='__main__')
'''
        done = subprocess.run([sys.executable, '-c', code], cwd=FACTORY, capture_output=True, text=True,
                              env={**self.env, 'PYTHONPATH': str(FACTORY)})
        self.assertEqual((done.returncode, done.stdout.strip()), (9, "DOOR 'AGREED WORDS'"), done.stderr)


if __name__ == '__main__':
    unittest.main()
