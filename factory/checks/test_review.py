"""Exercise the review budget and local delivery without model calls."""

import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

FACTORY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FACTORY))
import effort
import journal_read
import place
import review

TIMES = dict(introduced='works', exposed='unreachable', existing='fails the same way', unknown='does not start')


SCORES = dict(critical=3, major=6, minor=9)


def finding(identifier, severity, origin='introduced', criterion='AC-1'):
    return dict(id=identifier, criterion_id=criterion, kind='defect', severity=severity, score=SCORES[severity], area='spec', case='required', origin=origin,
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

    def repair(self, number, outcome='done'):
        return dict(role='coder', event='start', repair=number, granted=['Bash']), dict(role='coder', event='end', outcome=outcome)

    def path(self, name):
        (self.run_dir / 'order.json').write_text(json.dumps({'order': {'path': name, 'task': 'x'}}))

    def journal(self, *events):
        with (self.run_dir / 'journal.jsonl').open('a') as stream:
            stream.writelines(json.dumps(event) + '\n' for event in events)

    def say(self, why, number=1):
        self.env['DAG_PUSHBACK'] = json.dumps({'iteration': number, 'at': 'now', 'inputs': {'why': why}})
        done = self.script('said.py')
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def code(self):
        return subprocess.run(['bash', FACTORY / 'verdict.sh', 'sample', 'code'],
                              env=self.env, capture_output=True, text=True).stdout.strip()

    def approved_scope(self, task=True):
        """Build a real committed plan in a disposable checkout; no agent or VM."""
        self.checkout()
        name = 'work-s1-t2-1' if task else 'work-s1'
        self.run_dir.rename(self.run_dir.parent / name)
        self.run_dir = self.run_dir.parent / name
        self.project = self.run_dir / 'project'
        docs = self.project / 'docs/shapito'
        spec, part = docs / 'work', docs / 'work-s1'
        spec.mkdir(parents=True); part.mkdir(parents=True)
        ids = ['AC-1.1', 'AC-1.2', 'AC-1.3', 'AC-1.4']
        (spec / 'spec.md').write_text('\n'.join('- ' + c + ' WHEN a THEN b' for c in ids))
        def fenced(d): return '```json\n' + json.dumps(d) + '\n```\n'
        (spec / 'stories.md').write_text(fenced({'stories': [
            {'criteria': ids[:2], 'keeps': [ids[2]]},
            {'criteria': ids[2:], 'keeps': []},
        ]}))
        (part / 'tasks.md').write_text(fenced({'tasks': [
            {'closes': [ids[0]], 'advances': [], 'keeps': [ids[2]]},
            {'closes': [ids[1]], 'advances': [ids[3]], 'keeps': [ids[0], ids[2]]},
        ]}))
        required = [ids[1], ids[0]] if task else ids[:2]
        order = {'spec': 'SPEC@1', 'order': {'path': 'task' if task else 'story', 'task': 'x'}}
        (self.run_dir / 'order.json').write_text(json.dumps(order))
        self.git(self.project, 'add', '-A'); self.git(self.project, 'commit', '-qm', 'approved plan')
        return required

    def test_exact_approved_scope_is_derived_from_the_plan_not_reviewer(self):
        required = self.approved_scope()
        self.assertEqual(review.expected(self.run_dir), required)
        reply = answer(verdict='accept', status='met')
        reply['criteria'] = [dict(id=c, status='met', evidence='Observed.') for c in required]
        self.assertEqual(review.validate(reply, required=required), '')
        for rows in ([], reply['criteria'][:1], [dict(id='AC-999.1', status='met', evidence='Invented.')],
                     [*reply['criteria'], reply['criteria'][0]],
                     [dict(id=c, status='failed', evidence='Observed failure.') for c in required],
                     [dict(id=c, status='unchecked', evidence='Not checked.') for c in required]):
            self.assertTrue(review.validate({**reply, 'criteria': rows}, required=required), rows)
        unchecked = {**reply, 'verdict': 'undecided', 'criteria': [
            dict(id=c, status='unchecked' if i == 0 else 'met', evidence='No evidence.') for i, c in enumerate(required)]}
        self.assertEqual(review.validate(unchecked, required=required), '')
        blocked = {**reply, 'verdict': 'reject', 'criteria': [
            dict(id=c, status='failed' if i == 0 else 'met', evidence='Observed.') for i, c in enumerate(required)]}
        blocked['findings'] = [finding('F', 'critical', criterion=required[0])]
        self.assertEqual(review.validate(blocked, required=required), '')
        valid = {**reply, 'findings': [finding('N', 'minor', criterion=required[0])]}
        self.assertEqual(review.validate(valid, required=required), '')
        # An order from an older factory is derived, new orders pin the same exact scope.
        order = json.loads((self.run_dir / 'order.json').read_text())
        order['review_criteria'] = required
        (self.run_dir / 'order.json').write_text(json.dumps(order))
        self.assertEqual(review.expected(self.run_dir), required)
        order['review_criteria'] = []
        (self.run_dir / 'order.json').write_text(json.dumps(order))
        with self.assertRaisesRegex(ValueError, 'differs'):
            review.expected(self.run_dir)

    def versioned_telemetry_scope(self, exact_command=False):
        import plan
        self.approved_scope()
        task = self.project / 'docs/shapito/work-s1/tasks.md'
        doc = json.loads(task.read_text().split('```json\n')[1].split('\n```')[0])
        checks = [{'do': 'Optional telemetry: ' + case, 'see': 'Safe fallback', 'new': True}
                  for case in ('missing memory column', 'partial memory row', 'interrupted second sample drops first-table process')]
        if exact_command: checks = [{'do': 'python3 test_project.py', 'see': 'exit 0', 'new': False}]
        doc['tasks'][1] = dict(id='optional', closes=[], advances=[], keeps=[], check=checks)
        doc['check'] = 'python3 test_project.py'
        task.write_text('```json\n' + json.dumps(doc) + '\n```\n')
        p = plan.Plan('work-s1'); p.P = self.project
        ids = list(p.task_checks(2))
        w = json.loads((self.run_dir / 'order.json').read_text())
        w.update(review_scope_version=1, review_criteria=ids)
        w['order']['check'] = doc['check']
        (self.run_dir / 'order.json').write_text(json.dumps(w))
        self.git(self.project, 'add', '-A'); self.git(self.project, 'commit', '-qm', 'approved checks')
        return ids

    def test_optional_telemetry_no_story_ac_requires_all_three_task_checks_and_gate(self):
        ids = self.versioned_telemetry_scope()
        self.assertEqual(review.expected(self.run_dir), ids)
        self.assertEqual(len(ids), 3)
        self.assertTrue(all(c.startswith('TC-2-') for c in ids))
        head = self.git(self.project, 'rev-parse', 'HEAD')
        self.verdict(head, 'accept')
        (self.run_dir / 'reviewed').write_text('no')
        self.journal(dict(role='check-alone', event='end', outcome='done', version=head))
        def gate(): return subprocess.run([sys.executable, FACTORY / 'merge.py', self.run_dir.name, 'gate'], env=self.env, capture_output=True, text=True)
        self.assertNotEqual(gate().returncode, 0)  # generic project suite is not evidence of these scenarios
        rows = [dict(id=c, status='met', evidence='Observed the safe fallback.') for c in ids]
        for invalid in ([], rows[:2], [*rows, rows[0]], [*rows[:2], {**rows[2], 'status': 'unchecked'}], [*rows[:2], {**rows[2], 'status': 'failed'}]):
            reply = {**answer(verdict='accept', status='met'), 'criteria': invalid}
            self.assertTrue(review.validate(reply, required=ids), invalid)
            review.record(self.run_dir, reply, head, 'bad-review', 1)
            self.assertNotEqual(gate().returncode, 0)
        valid = {**answer(verdict='accept', status='met'), 'criteria': rows}
        self.assertEqual(review.validate(valid, required=ids), '')
        review.record(self.run_dir, valid, head, 'good-review', 2)
        self.assertEqual(gate().returncode, 0)
        w = json.loads((self.run_dir / 'order.json').read_text()); w.pop('review_criteria')
        (self.run_dir / 'order.json').write_text(json.dumps(w))
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            review.expected(self.run_dir)

    def test_telemetry_cases_share_an_explicit_approved_invariant(self):
        ids = self.versioned_telemetry_scope()
        head = self.git(self.project, 'rev-parse', 'HEAD')
        for i, case in enumerate(('missing memory column', 'partial memory row', 'interrupted second sample drops first-table process')):
            f = finding('F-' + str(i), 'critical', criterion=ids[i])
            f.update(root='Different wording ' + case, reproduction=dict(steps='Input ' + case, expected='Process inventory retained', actual='Process absent from inventory'),
                     identity=dict(invariant_id=ids[0], component='telemetry.reader', cause_id='optional-reader-invariant',
                                   case_id=case, evidence='Process discovery depends on completeness of optional telemetry instead of independently retaining observed process IDs.'))
            reply = answer(f, verdict='reject', status='failed')
            reply['criteria'] = [dict(id=c, status='failed' if c == ids[i] else 'met', evidence='Observed ' + case) for c in ids]
            self.assertEqual(review.validate(reply, (review.history(self.run_dir), [], ''), required=ids, identities=True), '')
            review.record(self.run_dir, reply, head, 'review', i + 1)
        self.assertEqual(review.outcome(self.run_dir), 'REDESIGN')

    def test_exact_approved_command_receipt_preserves_light_route(self):
        ids = self.versioned_telemetry_scope(exact_command=True)
        self.assertTrue(review.task_receipt_covers(self.run_dir, ids))
        head = self.git(self.project, 'rev-parse', 'HEAD')
        self.verdict(head, 'accept'); (self.run_dir / 'reviewed').write_text('no')
        def gate(): return subprocess.run([sys.executable, FACTORY / 'merge.py', self.run_dir.name, 'gate'], env=self.env, capture_output=True, text=True)
        self.journal(dict(role='check-alone', event='end', outcome='done', version=head, checked_version=head, check_command='true'))
        self.assertNotEqual(gate().returncode, 0)
        self.journal(dict(role='check-alone', event='end', outcome='done', version=head, checked_version='stale', check_command='python3 test_project.py'))
        self.assertNotEqual(gate().returncode, 0)
        self.journal(dict(role='check-alone', event='end', outcome='done', version=head, checked_version=head, check_command='python3 test_project.py'))
        result = gate()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_story_gate_rechecks_exact_scope_and_rejects_an_old_bad_approval(self):
        required = self.approved_scope(task=False)
        self.assertEqual(review.expected(self.run_dir), required)
        head = self.git(self.project, 'rev-parse', 'HEAD')
        reply = answer(verdict='accept', status='met')
        reply['criteria'] = []
        review.record(self.run_dir, reply, head, 'old-review', 1)
        self.verdict(head, 'accept')
        for mode in ('gate', 'deliver'):
            for f in ('approved-version', 'approved-head'):
                (self.run_dir / f).write_text(head)
            result = subprocess.run([sys.executable, FACTORY / 'merge.py', self.run_dir.name, mode],
                                    env=self.env, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('criterion scope differs', result.stderr)
            self.assertFalse((self.run_dir / 'approved-version').exists())
        reply['criteria'] = [dict(id=c, status='met', evidence='Checked.') for c in required]
        review.record(self.run_dir, reply, head, 'new-review', 2)
        result = subprocess.run([sys.executable, FACTORY / 'merge.py', self.run_dir.name, 'gate'],
                                env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.run_dir / 'approved-version').read_text(), head)

    def test_task_gate_allows_only_a_real_approved_check_alone_when_no_review_was_required(self):
        self.approved_scope()
        head = self.git(self.project, 'rev-parse', 'HEAD')
        self.verdict(head, 'accept')
        def gate():
            return subprocess.run([sys.executable, FACTORY / 'merge.py', self.run_dir.name, 'gate'],
                                  env=self.env, capture_output=True, text=True)
        self.assertNotEqual(gate().returncode, 0)
        (self.run_dir / 'reviewed').write_text('no')
        self.journal(dict(role='check-alone', event='end', outcome='done', version='stale'))
        self.assertNotEqual(gate().returncode, 0)
        self.journal(dict(role='check-alone', event='end', outcome='done', version=head[:7]))
        good = gate()
        self.assertEqual(good.returncode, 0, good.stderr)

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

    def test_score_below_five_returns_the_work_and_the_program_counts_severity(self):
        for score, severity in ((1, 'critical'), (4, 'critical'), (5, 'major'), (7, 'major'), (8, 'minor'), (10, 'minor')):
            reply = answer({**finding('A', 'minor'), 'score': score}, verdict='reject' if score < 5 else 'accept')
            self.assertEqual(review.validate(reply), '', score)
            self.assertEqual(review.validate(reply), '', score)  # a second look changes nothing
            self.assertEqual(reply['findings'][0]['severity'], severity, score)
            self.assertTrue(review.validate({**reply, 'verdict': 'accept' if score < 5 else 'reject'}), score)
        for score in (0, 11, True, None, '4'):
            self.assertTrue(review.validate(answer({**finding('A', 'minor'), 'score': score}, verdict='accept')), score)

    def test_constructed_case_is_not_ordinary_use(self):
        case = lambda score, verdict: review.validate(answer({**finding('A', 'minor'), 'case': 'constructed', 'score': score}, verdict=verdict))
        for score in (3, 4):
            reply = answer({**finding('A', 'minor'), 'case': 'constructed', 'score': score})
            self.assertEqual(review.validate(reply), '')
            self.assertEqual((reply['findings'][0]['score'], reply['verdict']), (5, 'accept'))
        self.assertEqual(case(2, 'reject'), '')  # a secret blocks wherever the case comes from
        self.assertEqual(case(6, 'accept'), '')

    def test_owner_sees_the_worst_score_of_each_area(self):
        reply = answer({**finding('A', 'major'), 'area': 'edges'}, {**finding('B', 'minor'), 'area': 'edges'}, verdict='accept')
        self.assertEqual(review.marks(reply), 'Оценки: ТЗ без оценки, качество кода 10, краевые случаи 6.')
        unsure = answer(verdict='undecided', status='unchecked')
        self.assertEqual(review.marks(unsure), 'Оценки: ТЗ без оценки, качество кода без оценки, краевые случаи без оценки.')

    def test_records_from_before_the_scores_still_block(self):
        old = {k: v for k, v in finding('A', 'critical').items() if k not in ('score', 'area', 'case')}
        entry = answer(old)
        self.assertEqual([row['id'] for row in review.blockers(entry)], ['A'])
        self.assertNotIn('Score', review.describe(entry['findings']))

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
        self.assertIn('ESCALATED', gate.stderr)  # the spent budget accepts nothing by itself
        self.assertNotEqual(gate.returncode, 0)
        (self.run_dir / 'take-as-debt').touch()
        gate = self.script('merge.py', 'gate')
        self.assertEqual(gate.returncode, 0, gate.stderr)
        self.assertEqual((self.run_dir / 'review-limit').read_text(), versions[-1])
        result = self.script('merge.py', 'deliver')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git(self.owner, 'show', 'shapito/sample:result'), 'third')
        self.assertEqual(self.git(self.owner, 'rev-parse', 'HEAD'), self.base)
        self.assertEqual(json.loads((self.run_dir / 'verdict').read_text())['verdict'], 'reject')

    def accepted(self):
        return [{k: e[k] for k in e if k not in ('at', 'event')} for e in review.journal_of(self.run_dir)
                if e.get('event') == 'accepted']

    def test_a_yes_is_written_once_with_the_size_of_the_work(self):
        self.checkout()
        (self.project / 'docs' / 'shapito').mkdir(parents=True)
        (self.project / 'docs' / 'shapito' / 'goal.md').write_text('a\nb\n')
        (self.project / 'picture').write_bytes(b'\0\1')
        self.git(self.project, 'add', '-A')
        version = self.version('one\ntwo\n')
        seen = [dict(at=1, role=role, event='end', outcome='done', version=version[:7]) for role in ('check', 'acceptor')]
        for path, verdict, project in (('task', 'accept', True), ('normal', 'accept', True), ('normal', 'reject', True),
                                       ('normal', 'accept', False)):
            with self.subTest(path=path, verdict=verdict, project=project):
                (self.run_dir / 'journal.jsonl').write_text('')
                self.journal(*seen)
                self.path(path)
                self.verdict(version, verdict)
                (self.run_dir / 'approved-version').write_text(version)
                if not project:
                    (self.run_dir / 'project-path').unlink()
                    (self.run_dir / 'delivered').unlink()
                for _ in range(2):  # the second time the branch or the copy is already there
                    result = self.script('merge.py', 'deliver')
                    self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.accepted(), [dict(
                    role='shapito' if path == 'task' else 'owner', verdict=verdict, version=version[:7],
                    size={'files': 2, 'added': 2, 'removed': 0})])

    def test_a_yes_to_another_version_is_a_new_yes(self):
        self.checkout()
        first, second = self.version('one'), self.version('two')
        self.path('normal')
        for version, returned in ((first, False), (second, False), (second, True)):
            if returned:
                self.journal(dict(at=1, role='owner', event='returned', version=second[:7]))
            for role in ('check', 'acceptor'):
                self.journal(dict(at=1, role=role, event='end', outcome='done', version=version[:7]))
            self.git(self.project, 'checkout', '-q', '--detach', version)
            self.verdict(version, 'reject')
            (self.run_dir / 'approved-version').write_text(version)
            for _ in range(2):  # another branch of this name is in the way: the yes was said all the same
                self.script('merge.py', 'deliver')
        self.assertEqual([e['version'] for e in self.accepted()], [first[:7], second[:7], second[:7]])
        self.assertEqual(sum(e['event'] == 'took-against' for e in review.journal_of(self.run_dir)), 3)

    def test_requirements_have_no_size_of_their_own(self):
        self.checkout()
        version = self.version('x')
        self.path('spec')
        self.verdict(version, 'accept')
        (self.run_dir / 'approved-version').write_text(version)
        self.script('merge.py', 'deliver')  # goes on to the papers, which this work has not
        self.assertEqual(self.accepted(), [dict(role='owner', verdict='accept', version=version[:7])])

    def test_failed_repair_keeps_last_checked_version_and_binds_gate_to_head(self):
        self.checkout()
        green = self.version('checked')
        self.record(green, finding('F', 'critical'))
        broken = self.version('failed tests')
        (self.run_dir / 'verdict').unlink()
        review.write_rows(self.run_dir / 'journal.jsonl', [
            *self.repair(1), *self.repair(2), dict(role='check', event='end', outcome='check-failed'),
        ])
        (self.run_dir / 'take-as-debt').touch()  # a task is saved with a blocking defect only on the owner's word
        gate = self.script('merge.py', 'gate')
        self.assertEqual(gate.returncode, 0, gate.stderr)
        self.assertEqual((self.run_dir / 'approved-version').read_text(), green)
        self.version('moved after gate')
        result = self.script('merge.py', 'deliver')
        self.assertIn('changed after the gate', result.stderr)
        self.assertEqual(self.accepted(), [])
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

    def test_broken_launches_are_neither_reviews_nor_repairs(self):
        self.journal(dict(role='acceptor', event='start'), dict(role='acceptor', event='end', outcome='broke'),
                     *self.repair(1, 'broke'), *self.repair(1, 'asks'), dict(role='coder', event='start', repair=1))
        self.assertEqual(review.counts(self.run_dir), (0, 0))
        self.journal(*self.repair(1, 'refused-result'))
        self.assertEqual(review.counts(self.run_dir), (0, 1))

    def test_reviewer_that_keeps_breaking_waits_for_the_owner(self):
        self.checkout()
        version = self.version('checked')
        self.verdict(version, 'reject')
        broken = dict(role='acceptor', event='start'), dict(role='acceptor', event='end', outcome='broke')
        self.journal(*broken, *broken)
        self.assertEqual(self.code(), 'reject')
        self.journal(*broken)
        self.assertEqual(self.code(), 'stuck')
        fourth = self.script('step.py', 'acceptor', 'Do not call a fourth model')
        self.assertEqual(fourth.returncode, 2)
        self.assertIn('several times in a row', fourth.stdout)
        self.journal(dict(role='owner', event='review-again'))
        self.assertFalse(review.stuck(self.run_dir))

    def test_repair_that_waits_is_not_made_again_whoever_broke(self):
        self.checkout()
        self.record(self.version('first'), finding('F', 'critical'))
        self.assertEqual(self.code(), 'reject')
        self.journal(*self.repair(1), *self.repair(2, 'refused-result'))
        self.assertTrue(review.exhausted(self.run_dir))
        third = self.script('step.py', 'coder', 'Do not repair a third time')
        self.assertEqual(json.loads(third.stdout)['outcome'], 'review-limit', third.stderr)
        for steps in ([], [('check', 'broke')], [('check', 'done'), ('acceptor', 'broke')]):
            for given in ('done', 'old-tests'):
                with self.subTest(steps=steps, given=given):
                    (self.run_dir / 'journal.jsonl').write_text('')
                    (self.run_dir / 'verdict').unlink(missing_ok=True)  # a rejoin removes it
                    self.journal(*self.repair(1), *self.repair(2, given),
                                 *(dict(role=role, event='end', outcome=outcome) for role, outcome in steps))
                    self.assertFalse(review.exhausted(self.run_dir))
                    self.assertEqual(self.code(), 'reject')
                    again = self.script('step.py', 'coder', 'Do not repair twice')
                    self.assertEqual((again.returncode, json.loads(again.stdout)['outcome']), (0, 'done'), again.stderr)
                    self.assertEqual(review.counts(self.run_dir), (1, 2))
                    if ('check', 'broke') in steps:
                        self.journal(dict(role='check', event='end', outcome='refused'))
                        self.assertTrue(review.pending(self.run_dir))
                        self.journal(dict(role='check', event='end', outcome='broke'))
                        self.assertFalse(review.pending(self.run_dir))
        self.journal(dict(role='check', event='end', outcome='check-failed'))
        self.assertTrue(review.exhausted(self.run_dir))
        for role in ('check-alone', 'acceptor'):
            self.journal(dict(role='coder', event='end', outcome='done'))
            self.assertTrue(review.pending(self.run_dir))
            self.journal(dict(role=role, event='end', outcome='done', review_round=2))
            self.assertFalse(review.pending(self.run_dir))

    def test_work_nobody_judged_goes_back_to_its_rounds(self):
        self.checkout()
        self.assertNotEqual(self.script('merge.py', 'gate').returncode, 0)
        self.assertTrue((self.run_dir / 'nothing-to-show').exists())

    def test_owner_hears_of_a_repair_the_factory_refused(self):
        for last in ('reject', 'accept', 'undecided'):
            with self.subTest(last=last):
                self.setUp()
                self.spend('reject', 'reject', last)
                self.assertEqual(self.script('merge.py', 'gate').returncode, 0)
                self.assertFalse((self.run_dir / 'set-aside').exists())
                self.say('One more try')
                self.journal(*self.repair(1, 'refused-result'))
                gate = self.script('merge.py', 'gate')
                self.assertEqual(gate.returncode, 0, gate.stderr)
                self.assertTrue((self.run_dir / 'set-aside').exists())

    def test_owner_is_asked_in_a_work_an_older_version_stopped(self):
        self.spend('reject', 'reject', 'reject')
        (self.run_dir / 'review-limit').write_text('old')
        self.assertEqual(self.script('merge.py', 'gate').returncode, 0)
        self.assertFalse((self.run_dir / 'review-limit').exists())

    def test_rejoined_work_keeps_the_words_of_its_author(self):
        self.checkout()
        self.version('before')
        (self.project / 'result').write_text('mine')
        patch = self.run_dir / 'waiting.patch'
        patch.write_text(self.git(self.project, 'diff') + '\n')
        self.git(self.project, 'checkout', '-q', '--', 'result')
        self.journal(dict(role='coder', event='end', outcome='old-tests', text='СЛОВА'))
        done = self.script('rejoin.py')
        self.assertEqual(done.stdout.strip(), 'done', done.stderr)
        self.assertEqual(review.journal_of(self.run_dir)[-1]['text'], 'СЛОВА')
        self.assertFalse(patch.exists())

    def test_gate_that_was_cut_off_still_shows_the_reviewed_version(self):
        seen = self.spend('reject', 'reject', 'accept')
        self.say('One more try')
        self.verdict(self.version('failed tests'), 'reject')
        self.journal(*self.repair(1, 'done'), dict(role='check', event='end', outcome='check-failed'))
        lock = self.project / '.git' / 'index.lock'
        lock.touch()
        self.assertNotEqual(self.script('merge.py', 'gate').returncode, 0)
        lock.unlink()
        self.assertEqual(self.script('merge.py', 'gate').returncode, 0)
        self.assertEqual(self.git(self.project, 'rev-parse', 'HEAD'), seen)

    def test_undecided_task_at_the_limit_escalates_without_delivery(self):
        self.checkout()
        version = self.version('checked')
        self.record(version, finding('F', 'critical'))
        self.record(version, finding('F', 'critical'))
        self.record(version, verdict='undecided', status='unchecked')
        result = self.script('merge.py', 'gate')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('ESCALATED', result.stderr)
        self.assertEqual((self.run_dir / 'escalated').read_text(), 'ESCALATED')
        self.assertFalse((self.run_dir / 'approved-version').exists())
        self.assertFalse((self.run_dir / 'delivered').exists())

    def spend(self, *verdicts):
        """Three reviews of three versions, the owner is the one to decide."""
        self.checkout()
        self.path('normal')
        for number, outcome in enumerate(verdicts):
            version = self.version(f'review {number}')
            found = [finding('F', 'critical')] if outcome == 'reject' else []
            self.record(version, *found, verdict=outcome, status='failed' if found else 'met')
        return version

    def test_words_of_the_owner_at_the_limit_buy_one_repair_and_one_review(self):
        for last in ('reject', 'accept'):
            with self.subTest(last=last):
                self.setUp()
                self.spend('reject', 'reject', last)
                self.assertEqual(self.code(), 'limit')
                self.assertEqual(self.script('merge.py', 'gate').returncode, 0)
                self.assertFalse((self.run_dir / 'delivered').exists())
                self.assertEqual(self.say('Do it otherwise'), '1')
                notes = (self.run_dir / 'notes').read_text()
                (self.assertIn if last == 'reject' else self.assertNotIn)('Finding F', notes)
                (self.run_dir / 'heard-return').unlink()  # cut off right after the journal
                self.assertEqual(self.say('Do it otherwise'), '1')
                self.assertEqual(review.caps(self.run_dir), (4, 1))
                self.assertEqual(self.code(), 'reject')
                self.assertFalse((self.run_dir / 'owner-review-hold').exists())
                self.record(self.version('asked for'), verdict='accept', status='met')
                self.assertEqual(self.code(), 'limit')
                self.assertEqual(self.say('And this', 2), '2')
                self.assertEqual(review.caps(self.run_dir)[0], 5)

    def test_words_before_the_limit_buy_nothing(self):
        self.spend('reject', 'accept')
        self.say('Not that')
        self.assertEqual(review.caps(self.run_dir), (3, 2))

    def test_yes_at_the_limit_takes_the_version_the_reviewer_saw(self):
        for last in ('reject', 'accept', 'undecided'):
            with self.subTest(last=last):
                self.setUp()
                seen = self.spend('reject', 'reject', last)
                self.say('One more try')
                failed = self.version('failed tests')
                self.verdict(failed, 'reject')
                self.journal(*self.repair(1), dict(role='check', event='end', outcome='check-failed'))
                gate = self.script('merge.py', 'gate')
                self.assertEqual(gate.returncode, 0, gate.stderr)
                self.assertTrue((self.run_dir / 'set-aside').exists())
                self.assertEqual(self.git(self.project, 'rev-parse', 'HEAD'), seen)
                self.assertEqual(json.loads((self.run_dir / 'verdict').read_text()), {'verdict': last, 'version': seen})
                self.assertEqual(self.git(self.project, 'rev-parse', f'refs/attempts/{failed}'), failed)
                self.assertEqual(self.script('merge.py', 'gate').returncode, 0)  # cut off and started again
                self.assertTrue((self.run_dir / 'set-aside').exists())
                result = self.script('merge.py', 'deliver')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.git(self.owner, 'show', 'shapito/sample:result'), 'review 2')
                took = [e['role'] for e in review.journal_of(self.run_dir) if e['event'] == 'took-against']
                self.assertEqual(took, [] if last == 'accept' else ['owner'])

    def test_work_closed_by_an_older_version_stays_closed(self):
        self.spend('reject', 'reject', 'accept')
        self.assertEqual(self.script('merge.py', 'gate').returncode, 0)
        (self.run_dir / 'owner-review-hold').write_text('Do a separate fix')
        blocked = self.script('merge.py', 'deliver')
        self.assertIn('owner returned', blocked.stderr)
        self.assertFalse((self.run_dir / 'delivered').exists())

    def test_level_of_the_work_sets_the_number_of_reviews(self):
        self.checkout()
        for order, most in ((dict(path='light'), 1), (dict(path='normal'), 2), (dict(path='strict'), 3),
                            (dict(path='spec', stakes='normal'), 2), (dict(path='spec'), 3), (dict(path='story'), 3)):
            with self.subTest(order=order):
                for name in ('effort.json', 'journal.jsonl', 'reviews.jsonl'):
                    (self.run_dir / name).unlink(missing_ok=True)
                effort.settle(self.run_dir, dict(order, if_wrong='Money is lost.', why='Others use it.'))
                self.assertEqual(review.caps(self.run_dir), (most, 2))
                said = [e for e in review.journal_of(self.run_dir) if e['event'] == 'effort']
                self.assertEqual([(e['reviews'], e['why']) for e in said],
                                 [] if order in (dict(path='spec'), dict(path='story')) else [(most, 'Money is lost. Others use it.')])
                for number in range(1, most + 1):
                    self.assertFalse(review.exhausted(self.run_dir))
                    review.record(self.run_dir, answer(finding('F', 'critical')), 'v', 'review', number)
                self.assertTrue(review.exhausted(self.run_dir))

    def test_slip_in_the_only_repair_of_a_normal_work_is_corrected(self):
        effort.settle(self.run_dir, dict(path='normal', if_wrong='x', why='x'))
        self.record('v', finding('F', 'critical'))
        failed = dict(role='check', event='end', outcome='check-failed')
        self.journal(*self.repair(1), failed)
        self.assertFalse(review.exhausted(self.run_dir))
        self.journal(*self.repair(2), failed)
        self.assertTrue(review.exhausted(self.run_dir))

    def test_broken_table_does_not_use_up_an_order(self):
        source = (FACTORY / 'order.py').read_text()
        self.assertLess(source.index('effort.table()'), source.index('R.mkdir('))

    def test_level_sets_the_model_and_the_depth(self):
        kits = {name: json.loads((FACTORY / 'roles' / f'{name}.json').read_text()) for name in
                ('coder', 'coder-codex', 'acceptor', 'tester', 'architect', 'check')}
        table = effort.table()
        for level, claude, codex in (('light', 'medium', 'low'), ('normal', 'medium', 'low'), ('strict', 'medium', 'low')):
            for name, kit in kits.items():
                with self.subTest(level=level, role=name):
                    model = 'claude-sonnet-5-6' if (level, name) == ('light', 'coder') else kit['model']
                    depth = dict(claude=claude, codex=codex).get(kit['program'])
                    self.assertEqual(effort.pick(table[level], name, kit), (model, depth))
        for row in (None, {'level': 'light', 'reviews': 1}):
            self.assertEqual(effort.pick(row, 'coder', kits['coder']), (kits['coder']['model'], None))

    def test_wrong_table_is_refused(self):
        good = json.loads((FACTORY / 'effort.json').read_text())
        home = self.home / 'factory'
        for name in ('roles', 'guest'):
            (home / name).parent.mkdir(exist_ok=True)
            (home / name).symlink_to(FACTORY / name)
        with mock.patch.object(effort.place, 'F', home):
            for level, change in (('light', {}), ('light', {'models': {'nobody': 'claude-opus-5-6'}}),
                                  ('light', {'models': {'coder': 'gpt-6.2-sol'}}), ('light', {'models': {'coder': 'claude-sonet-5-6'}}),
                                  ('light', {'models': []}), ('light', {'models': {'check': 'claude-opus-5-6'}}),
                                  ('strict', {'codex': 'max', 'models': {'acceptor': 'gpt-5.5'}}),
                                  ('strict', {'models': {'acceptor': 'claude-opus-5-6'}}),
                                  ('strict', {'models': {'acceptor': 'gpt-0'}}), ('normal', {'claude': 'deep'}),
                                  ('normal', {'codex': 'ultra'}), ('normal', {'claude': None}), ('normal', {'reviews': 0}),
                                  ('normal', {'more': 1}), ('urgent', good['light'])):
                with self.subTest(level=level, change=change):
                    (home / 'effort.json').write_text(json.dumps({**good, level: {**good.get(level, {}), **change}}))
                    if change:
                        self.assertRaises(ValueError, effort.table)
                    else:
                        self.assertEqual(effort.table(), good)

    def test_program_is_told_the_depth_only_when_there_is_one(self):
        sys.path.insert(0, str(FACTORY / 'guest'))
        self.addCleanup(sys.path.remove, str(FACTORY / 'guest'))
        import depth
        self.assertEqual(depth.claude({'model': 'm', 'depth': 'high'}), ['--model', 'm', '--effort', 'high'])
        self.assertEqual(depth.codex({'model': 'm', 'depth': 'high'}), 'model = "m"\nmodel_reasoning_effort = "high"\n')
        for job in ({'model': 'm'}, {'model': 'm', 'depth': None}):
            self.assertEqual(depth.claude(job), ['--model', 'm'])
            self.assertEqual(depth.codex(job), 'model = "m"\nmodel_reasoning_effort = "low"\n')

    def test_parts_and_tasks_keep_the_row_the_work_began_with(self):
        effort.settle(self.run_dir, dict(path='spec', stakes='light', if_wrong='x', why='x'))
        kept = effort.of(self.run_dir)
        part, task = (self.run_dir.parent / name for name in ('sample-s1', 'sample-s1-t1-1'))
        for above, run in ((self.run_dir, part), (part, task)):
            run.mkdir()
            effort.inherit(above, run)
            effort.inherit(above, run)
            self.assertEqual(effort.of(run), kept)
            self.assertEqual([e['reviews'] for e in review.journal_of(run)], [1])
        self.assertEqual(review.caps(task), (1, 2))
        old = self.run_dir.parent / 'old'
        old.mkdir()
        effort.inherit(old, part)
        self.assertEqual(effort.of(part), kept)
        effort.inherit(old, old)
        self.assertIsNone(effort.of(old))

    def test_level_is_written_before_the_process_starts(self):
        fake = self.home / 'bin' / 'dagu'
        fake.parent.mkdir()
        fake.write_text('#!/bin/sh\ncd "$SHAPITO_HOME/runs/work"; cp effort.json ../../seen; cp journal.jsonl ../../told\n')
        fake.chmod(0o755)
        order = dict(task='x', for_whom='x', done_when='x', check='x', if_wrong='x', importance='x', urgency='x',
                     path='light', why='x')
        code = '''
import runpy, sys, order
sys.argv = ['order.py', 'start', 'work', *sys.argv[1:]]
import subprocess
real = subprocess.run
def run(cmd, *a, **k):
    if 'talk.py' in str(cmd[1]) and cmd[2] == 'check':
        return real([sys.executable, '-c', 'import json,sys; print(json.dumps(json.load(open(sys.argv[1]))["order"]))', cmd[3]], *a, **k)
    return real(cmd, *a, **k)
subprocess.run = run
runpy.run_path('order.py', run_name='__main__')
'''
        given = self.home / 'given.json'
        given.write_text(json.dumps(dict(order=order, offered=['light'], say='x', approved=dict(words='да', digest='d'))))
        done = subprocess.run([sys.executable, '-c', code, str(given), str(self.home)], cwd=FACTORY, capture_output=True,
                              text=True, env={**self.env, 'PYTHONPATH': str(FACTORY), 'PATH': f'{fake.parent}:{os.environ["PATH"]}'})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads((self.home / 'seen').read_text()), {'level': 'light', **effort.table()['light']})
        self.assertIn('effort', [json.loads(line)['event'] for line in (self.home / 'told').read_text().splitlines()])

    def test_every_path_with_an_owner_asks_them_at_the_limit(self):
        for name in ('light', 'normal', 'strict', 'story'):
            text = (FACTORY / f'dags/path-{name}.yaml').read_text()
            step = text[text.index('  - id: owner\n'):text.index('  - id: deliver\n')]
            self.assertIn('human.task', step)
            self.assertNotIn('preconditions', step)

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
        idea = {**minor, 'kind': 'suggestion', 'score': None, 'area': None, 'case': None, 'reproduction': None}
        self.assertTrue(review.validate(answer(idea, verdict='accept')))
        self.assertEqual(review.validate(answer({**idea, 'origin': None}, verdict='accept')), '')

    def test_schema_asks_for_what_the_check_demands(self):
        schema = json.loads((FACTORY / 'guest/review.schema.json').read_text())['properties']['findings']['items']
        self.assertEqual(set(schema['required']), set(schema['properties']))
        self.assertEqual(set(schema['required']), set(finding('F', 'critical')) - {'severity'} | {'root', 'harm', 'reopens', 'identity'})  # the program counts severity, older reviews lack the last three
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
        return self.ask('def older(run):', 'def remarks(run):', "older('sample')")

    def ask(self, first, after, call):
        # ask.py is a program: only its functions are run here
        source = (FACTORY / 'ask.py').read_text()
        body = source[source.index(first):source.index(after)]
        for helper in ('def git(', 'def events(', 'def verdict(', 'def accepted('):
            body += '\n' + next(line for line in source.splitlines() if line.startswith(helper))
        if 'def older(' not in body:
            body += '\ndef older(run): pass'
        shown = subprocess.run([sys.executable, '-c', f'import json, place, review, subprocess\n{body}\n{call}'],
                               cwd=FACTORY, env={**self.env, 'PYTHONPATH': str(FACTORY)}, capture_output=True, text=True)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        return shown.stdout

    def test_owner_reads_the_words_about_the_version_shown(self):
        self.checkout()
        made = self.version('shown')
        kept = self.version('passports')  # the check adds a commit of its own
        failed = self.version('failed')
        self.git(self.project, 'reset', '-q', '--hard', kept)
        self.verdict(kept, 'accept')
        self.journal(*(dict(at=1, role='coder', event='end', outcome='done', version=version[:7], text=text)
                       for version, text in ((made, 'WORDS-SHOWN'), (failed, 'WORDS-FAILED'))))
        (self.run_dir / 'set-aside').write_text(kept)
        shown = self.ask('def told(run):', 'def paper(run):', "told('sample')")
        self.assertIn('WORDS-SHOWN', shown)
        self.assertNotIn('WORDS-FAILED', shown)
        self.assertIn('Последняя правка не удалась', shown)

    def test_last_word_about_a_finding_counts(self):
        self.record('one', finding('F', 'critical', 'existing', None), verdict='accept', status='met')
        later = {**finding('F', 'critical', 'existing'), 'title': 'Said in other words'}
        self.record('two', later, verdict='accept', status='met')
        self.assertEqual(review.spared(review.history(self.run_dir)), [later])

    def test_unclear_origin_at_the_limit_is_escalated_with_its_finding(self):
        self.checkout()
        version = self.version('checked')
        for _ in range(3):
            self.record(version, finding('F', 'critical', 'unknown', None), verdict='undecided', status='met')
        gate = self.script('merge.py', 'gate')
        self.assertNotEqual(gate.returncode, 0)
        self.assertIn('ESCALATED', gate.stderr)
        self.assertIn('Finding F', gate.stderr)
        self.assertEqual((self.run_dir / 'escalated').read_text(), 'ESCALATED')
        self.assertNotEqual(self.script('merge.py', 'deliver').returncode, 0)
        self.assertFalse((self.run_dir / 'delivered').exists())
        self.assertEqual(self.git(self.owner, 'rev-parse', 'HEAD'), self.base)

    def test_escalated_without_any_completed_review_cannot_be_debt(self):
        self.checkout()
        task = self.home / 'runs' / 'sample-t1-1'
        self.run_dir.rename(task)
        (task / 'escalated').write_text('ESCALATED')
        shown = self.ask('def escalated(run):', 'def aside(run):',
                         "def ask(*args): return 'долг'\ndef yes(a): return a == 'да'\nprint(escalated('sample'))")
        self.assertIn('Нет завершённой приёмки', shown)
        self.assertIn('False', shown)
        self.assertTrue((task / 'escalated').exists())
        self.assertFalse((task / 'take-as-debt').exists())
        shown = self.ask('def escalated(run):', 'def aside(run):',
                         "def ask(*args): return 'да'\ndef yes(a): return a == 'да'\nprint(escalated('sample'))")
        self.assertIn('True', shown)
        self.assertFalse((task / 'escalated').exists())
        self.assertFalse((task / 'take-as-debt').exists())
        self.assertEqual(json.loads((task / 'verdict').read_text())['verdict'], 'reject')
        self.assertEqual(review.journal_of(task)[-1]['event'], 'returned')

    def test_unclear_origin_at_the_limit_is_for_the_owner_where_one_is_asked(self):
        self.checkout()
        version = self.version('checked')
        (self.run_dir / 'order.json').write_text(json.dumps({'order': {'path': 'normal', 'task': 'x'}}))
        for _ in range(3):
            self.record(version, finding('F', 'critical', 'unknown', None), verdict='undecided', status='met')
        self.assertEqual(self.script('merge.py', 'gate').returncode, 0)
        self.assertFalse((self.run_dir / 'review-limit').exists())
        self.assertTrue((self.run_dir / 'owner-decides').exists())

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
        done = self.ask_door('acceptor')
        self.assertEqual((done.returncode, done.stdout.strip()), (9, "DOOR 'AGREED WORDS'"), done.stderr)

    def recorded(self, *lines):
        folder = self.run_dir / 'session'
        folder.mkdir(exist_ok=True)
        (folder / 'events.jsonl').write_text(''.join(json.dumps(
            {'at': '1', 'event': 'output', 'from': 'program', 'line': json.dumps(line)}) + '\n' for line in lines))
        both = journal_read.read(folder)['spent'], journal_read.spent(folder)
        self.assertEqual(*both)  # a new run and an old one are counted alike
        return both[0]

    def test_kinds_of_tokens_are_kept_apart_and_unnamed_ones_stay_unknown(self):
        self.assertEqual(self.recorded(
            {'type': 'system', 'subtype': 'init', 'model': 'm-1', 'claude_code_version': '9.9'},
            {'type': 'result', 'result': 'x', 'usage': {
                'input_tokens': 1, 'cache_read_input_tokens': 20, 'cache_creation_input_tokens': 300,
                'output_tokens': 7, 'output_tokens_details': {'thinking_tokens': 0}}}),
            {'named': 'm-1', 'program_version': '9.9', 'usage': {
                'in': 321, 'out': 7, 'cached': 20, 'cache_written': 300, 'reasoning': 0, 'final': True}})
        self.assertEqual(self.recorded({'type': 'turn.completed', 'usage': {
            'input_tokens': 50, 'cached_input_tokens': 40, 'output_tokens': 5}}),
            {'usage': {'in': 50, 'out': 5, 'cached': 40, 'final': True}})

    def test_a_run_that_was_cut_off_keeps_the_kinds_it_named(self):
        message = lambda i, usage: json.dumps({'type': 'assistant', 'message': {'id': i, 'content': [], 'usage': usage}})
        lines = [message('a', {'input_tokens': 1, 'cache_read_input_tokens': 10, 'output_tokens': 2}),
                 message('b', {'input_tokens': 1, 'cache_read_input_tokens': 30, 'output_tokens': 2})]
        (self.run_dir / 'events.jsonl').write_text(''.join(json.dumps(
            {'at': '1', 'event': 'output', 'from': 'program', 'line': line}) + '\n' for line in lines))
        self.assertEqual(journal_read.read(self.run_dir)['spent'],
                         {'usage': {'in': 42, 'out': 4, 'cached': 40, 'final': False}})

    def test_the_journal_says_why_a_role_starts(self):
        started = dict(role='coder', event='start')
        ended = lambda outcome: dict(role='coder', event='end', outcome=outcome)
        cases = [
            ([], 'first'),
            ([dict(role='tester', event='start'), ended('refused')], 'first'),
            ([started], 'retry'),
            ([started, dict(role='coder', event='lost')], 'retry'),
            ([started, dict(role='coder', event='lost'), ended('done')], 'retry'),
            ([started, ended('broke'), ended('refused')], 'retry'),
            ([started, ended('done'), dict(role='check', event='end', outcome='broke')], 'again'),
            ([started, ended('refused-result')], 'again'),
            ([started, ended('refused'), dict(role='coder', event='lost')], 'retry'),
            ([started, ended('done'), ended('review-limit')], 'again'),
            ([started, ended('broke'), started, ended('done')], 'again'),
        ]
        for events, expected in cases:
            with self.subTest(events=events):
                self.assertEqual(journal_read.cause(events, 'coder'), expected)

    def test_the_factory_knows_its_version(self):
        with mock.patch.object(place, 'F', self.home / 'v9.9.9' / 'factory'):
            self.assertEqual(place.version(), 'v9.9.9')
        with mock.patch.object(place, 'F', self.home / 'copy' / 'factory'):
            self.assertEqual(place.version(), '')
        self.assertEqual(place.version(), subprocess.check_output(
            ['git', '-C', FACTORY, 'describe', '--tags', '--always', '--dirty'], text=True).strip())

    def ask_door(self, role, stale=''):
        """Start a role up to the door. STALE: a source the registered list of prompts knows with another content."""
        binary = self.home / 'bin' / 'shapito'
        binary.parent.mkdir(exist_ok=True)
        binary.write_text(f'''#!{sys.executable}
import json, pathlib, sys
body = pathlib.Path(sys.argv[-1]).read_text().split('---\\n', 2)[-1]
if sys.argv[-1].endswith('prompt-sources.md') and {stale!r}:
    known = json.loads(body); known[{stale!r}] = '0' * 64; body = json.dumps(known)
print(json.dumps(dict(id='P', revision=1, body=body)))
''')
        binary.chmod(0o755)
        # the door is replaced: it says what it was asked and lets no model start
        code = '''
import runpy, sys, order
def need(run, path=None, task=None):
    print('DOOR', repr(task))
    raise SystemExit(9)
order.need = need
sys.argv = ['step.py', 'sample', sys.argv[1], 'AGREED WORDS']
runpy.run_path('step.py', run_name='__main__')
'''
        return subprocess.run([sys.executable, '-c', code, role], cwd=FACTORY, capture_output=True, text=True,
                              env={**self.env, 'PYTHONPATH': str(FACTORY)})

    def test_role_does_not_start_on_a_source_changed_past_its_passport(self):
        for name in ('factory/roles/coder.json', 'factory/tongue.py', 'factory/instruments.py'):
            with self.subTest(name=name):
                self.setUp()
                self.checkout()
                done = self.ask_door('coder', stale=name)
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                self.assertIn(f'{name}: static prompt source', done.stdout)
                self.assertNotIn('DOOR', done.stdout)
        self.assertEqual(self.ask_door('coder').returncode, 9)  # with nothing changed it goes on

    def test_accepted_verdict_does_not_open_the_gate_for_another_version(self):
        for path in ('task', 'light', 'normal', 'strict'):
            with self.subTest(path=path):
                self.setUp()
                self.checkout()
                self.path(path)
                self.verdict(self.version('checked'), 'accept')
                self.version('added after the review')
                gate = self.script('merge.py', 'gate')
                self.assertIn('not accepted', gate.stderr)
                self.assertNotEqual(gate.returncode, 0)
                self.assertTrue((self.run_dir / 'nothing-to-show').exists())
                self.assertFalse((self.run_dir / 'approved-version').exists())
                self.git(self.project, 'checkout', '-q', '--detach', 'HEAD~1')
                self.assertEqual(self.script('merge.py', 'gate').returncode, 0)  # the very version that was judged

    def test_tool_that_was_not_granted_does_nothing(self):
        mark = self.home / 'mark'
        calls = [('run', {'command': f'touch {mark}'}), ('write_file', {'path': str(mark), 'content': 'x'}),
                 ('stage', {'name': 'tests'}), ('read_file', {'path': __file__})]
        requests = [{'id': 0, 'method': 'tools/list'}] + [
            {'id': number, 'method': 'tools/call', 'params': {'name': tool, 'arguments': arguments}}
            for number, (tool, arguments) in enumerate(calls, 1)]
        for granted in ('read_file', ''):
            with self.subTest(granted=granted):
                bench = subprocess.run([sys.executable, FACTORY / 'guest/mcp.py', granted], env=self.env, text=True,
                                       input=''.join(json.dumps(x) + '\n' for x in requests), capture_output=True, timeout=20)
                offered, *answers = [json.loads(line)['result'] for line in bench.stdout.splitlines()]
                self.assertEqual([tool['name'] for tool in offered['tools']], [granted] if granted else [])
                self.assertEqual(len(answers), len(calls))
                for (tool, _), reply in zip(calls, answers):
                    with self.subTest(tool=tool):
                        self.assertEqual(reply['isError'], tool != granted)
                        self.assertEqual('is not granted' in reply['content'][0]['text'][:60], tool != granted)
                self.assertFalse(mark.exists())

    def test_reconciled_passports_are_saved_without_the_lock_ignored_or_not(self):
        self.checkout()
        binary = self.home / 'bin' / 'shapito'
        binary.parent.mkdir()
        # like the Archivist it writes the journal and a revision and leaves a lock; the refusal to verify stops the step before any sandbox
        binary.write_text(f'''#!{sys.executable}
import pathlib, sys
if '-verify' in sys.argv: sys.exit('STOP')
open('.sdd/lock', 'w').close()
new = pathlib.Path('.sdd/objects'); new.mkdir(exist_ok=True); (new / str(len(list(new.iterdir())))).touch()
open('.sdd/journal.jsonl', 'a').write('RECONCILED\\n')
''')
        binary.chmod(0o755)
        (self.project / '.sdd').mkdir()
        (self.project / '.sdd/journal.jsonl').write_text('')
        for number, ignored in enumerate(('', '.sdd/lock\n', '.sdd/\n')):
            with self.subTest(ignored=ignored):
                (self.project / '.gitignore').write_text(ignored)
                self.git(self.project, 'add', '-f', '.gitignore', '.sdd/journal.jsonl')
                self.git(self.project, 'commit', '-qm', 'start')
                done = self.script('step.py', 'check', 'x')
                self.assertEqual(done.returncode, 5, done.stderr)
                self.assertIn('STOP', done.stdout)
                self.assertEqual(self.git(self.project, 'log', '-1', '--format=%s', '--name-only').split('\n'),
                                 ['Reconcile document passports', '', '.sdd/journal.jsonl', f'.sdd/objects/{number}'])

    def test_command_that_reads_its_input_does_not_take_the_next_request(self):
        stage = self.home / 'stage'
        stage.write_text('#!/bin/sh\ncat\n')
        stage.chmod(0o755)
        bench = subprocess.Popen([sys.executable, FACTORY / 'guest/mcp.py', 'run,stage'], text=True, bufsize=1,
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, start_new_session=True,
                                 env={**self.env, 'PATH': f"{self.home}:{os.environ['PATH']}"})
        self.addCleanup(bench.stdout.close)
        self.addCleanup(bench.stdin.close)
        self.addCleanup(bench.wait)
        self.addCleanup(os.killpg, bench.pid, signal.SIGKILL)
        for number, (tool, arguments) in enumerate((('run', {'command': 'cat; true'}), ('stage', {'name': 'tests'}),
                                                    ('run', {'command': 'echo next'}))):
            bench.stdin.write(json.dumps({'id': number, 'method': 'tools/call',
                                          'params': {'name': tool, 'arguments': arguments}}) + '\n')
            self.assertTrue(select.select([bench.stdout], [], [], 10)[0], f'{tool} waits for input')
            self.assertEqual(json.loads(bench.stdout.readline())['id'], number)


if __name__ == '__main__':
    unittest.main()
