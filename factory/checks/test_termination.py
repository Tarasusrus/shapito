"""Where a work ends: one case for each line of the policy the owner agreed to."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import review


def finding(identifier='F', case='required', root=None, score=3, origin='introduced', harm=None):
    return dict(id=identifier, criterion_id='AC-1', kind='defect', severity='critical' if score < 5 else 'minor', score=score,
                area='spec', case=case, origin=origin, base_result='b', title='Finding ' + identifier, impact='i', root=root,
                harm=harm, reproduction=dict(steps='s', expected='e', actual='a'), owner_note=None)


def answer(*findings, verdict='reject'):
    return dict(verdict=verdict, receipt='r', criteria=[dict(id='AC-1', status='met', evidence='e')],
                findings=list(findings), owner='o')


class Work(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name).resolve()
        self.R = self.home / 'runs' / 'w'
        self.R.mkdir(parents=True)

    def reviewed(self, *answers):
        (self.R / 'reviews.jsonl').write_text(''.join(json.dumps(a) + '\n' for a in answers))

    def log(self, *events):
        with open(self.R / 'journal.jsonl', 'a') as f:
            f.write(''.join(json.dumps(e) + '\n' for e in events))


class Outcomes(Work):
    def test_the_table(self):
        spare = finding('N', score=7)
        for reviews, end in (([answer(verdict='accept')], 'ACCEPTED'),
                             ([answer(spare, verdict='accept')], 'ACCEPTED_WITH_FINDINGS'),
                             ([answer(finding())], 'REWORK'),
                             ([answer(finding())] * 3, 'ESCALATED'),
                             ([answer(verdict='undecided')], 'ESCALATED'),
                             ([answer(verdict='undecided')] * 3, 'ESCALATED'),
                             ([answer(finding('A', root='c')), answer(finding('B', root='c')), answer(finding('C', root='c'))], 'REDESIGN')):
            self.reviewed(*reviews)
            self.assertEqual(review.outcome(self.R), end)

    def test_outside_the_contract_and_unproven_do_not_return_the_work(self):
        for case, origin, harm, verdict in (('constructed', 'introduced', None, 'accept'), ('unknown', 'introduced', None, 'accept'),
                                            ('required', 'introduced', None, 'reject'), ('recorded', 'introduced', None, 'reject'),
                                            ('constructed', 'introduced', 'leak', 'reject'), ('unknown', 'introduced', 'loss', 'reject')):
            f = finding(case=case, origin=origin, harm=harm, score=2)
            del f['severity']
            got = answer(f)
            self.assertEqual(review.validate(got, ([], [], '', {'AC-1'})), '', (case, harm))
            self.assertEqual(got['verdict'], verdict, (case, harm))

    def test_one_cause_asks_for_another_design_once_and_then_for_the_owner(self):
        three = answer(finding('A', root='c'), finding('B', root='c'), finding('C', root='c'))
        self.reviewed(three)
        self.assertEqual(review.outcome(self.R), 'REDESIGN')
        self.assertFalse(review.exhausted(self.R))  # the next work is the other design
        for words in ('one cause, «c»', 'change the design', 'Finding A', 'Finding C'):
            self.assertIn(words, review.redesign(self.R))
        self.log(dict(role='coder', event='redesign', cause='c', after=1))
        self.assertFalse(review.exhausted(self.R))  # no review has seen it yet: a failed check may still be repaired
        self.reviewed(three, three)
        self.assertTrue(review.exhausted(self.R))
        self.log(dict(role='owner', event='returned', after=0), dict(role='coder', event='redesign', cause='other', after=0))
        self.assertFalse(review.exhausted(self.R))  # a second cause has its own try
        (self.R / 'journal.jsonl').write_text('')
        self.reviewed(three, answer(finding('D', root='other')))  # the cause is gone
        self.assertFalse(review.exhausted(self.R))
        self.assertEqual(review.redesign(self.R), '')

    def test_different_causes_ask_for_no_other_design(self):
        self.reviewed(answer(finding('A', root='a'), finding('B', root='b'), finding('C', root=None), finding('D', root='a')))
        self.assertEqual(review.redesign(self.R), '')
        self.assertEqual(review.outcome(self.R), 'REWORK')

    def test_confirmed_cause_identity_ignores_labels_but_not_cases_or_invariants(self):
        import registry
        def telemetry(identifier, label, case_id, cause='optional-read', component='telemetry.reader', status='required'):
            return {**finding(identifier, case=status, root=label), 'identity': dict(
                invariant_id='AC-1', component=component, cause_id=cause, case_id=case_id,
                evidence='The same missing-field invariant at the reader boundary.'),
                'reproduction': dict(steps='Exercise ' + case_id, expected='Fallback', actual='Crash')}
        missing = telemetry('F1', 'missing metadata', 'missing')
        renamed = telemetry('F2', 'no telemetry', 'missing')
        partial = telemetry('F3', 'incomplete attributes', 'partial')
        invalid = telemetry('F4', 'malformed payload', 'invalid')
        unrelated = telemetry('F5', 'missing metadata', 'other', cause='unrelated-write')
        hypothetical = telemetry('F6', 'new wording', 'hypothetical', status='constructed')
        ambiguous = {**telemetry('F7', 'missing metadata', 'unknown'), 'identity': None}
        for extra in (renamed, unrelated, hypothetical, ambiguous):
            self.reviewed(answer(missing, partial), answer(extra))
            self.assertIsNone(review.one_cause(self.R), extra)
            self.assertNotEqual(review.outcome(self.R), 'REDESIGN')
        self.reviewed(answer(missing), answer(renamed, partial), answer(invalid))
        self.assertEqual(review.one_cause(self.R), registry.cause_key(missing))
        self.assertEqual(review.outcome(self.R), 'REDESIGN')
        self.assertIn('change the design', review.redesign(self.R))
        entries = registry.add([], [missing, renamed, partial, unrelated, hypothetical, ambiguous, invalid], 'w-s1', 'contract')
        self.assertEqual(len(entries), 3)
        self.assertEqual(entries[0]['cases'], ['missing', 'partial', 'invalid'])
        self.assertEqual(set(entries[0]['case_evidence']), {'missing', 'partial', 'invalid'})
        self.assertEqual(entries[1]['cases'], ['other'])
        self.assertEqual(entries[2]['cases'], [])
        # A closed/resolved causal class never triggers redesign solely from history.
        self.reviewed(answer(missing, partial, invalid), answer(unrelated))
        self.assertIsNone(review.one_cause(self.R))
        # An explicit historical mapping must match the invariant/component and the same reproduction keeps its ID.
        known = ([answer(missing)], [], '')
        def judged(f):
            return review.validate(answer({k: v for k, v in f.items() if k != 'severity'}), known, required=['AC-1'], identities=True)
        self.assertEqual(judged(renamed), '')
        self.assertTrue(judged({**renamed, 'identity': {**renamed['identity'], 'invariant_id': 'AC-UNKNOWN'}}))
        self.assertTrue(judged(telemetry('F8', 'different component', 'partial', component='other')))
        self.assertTrue(judged({**renamed, 'identity': {**renamed['identity'], 'case_id': 'renamed-case'}}))
        self.assertEqual(judged(ambiguous), '')

    def test_time_and_tokens_stop_repairs(self):
        self.reviewed(answer(finding()))
        for spent in (dict(sec=review.MAX_MINUTES * 60), dict(usage={'in': review.MAX_MTOKENS * 10**6, 'out': 0})):
            (self.R / 'journal.jsonl').write_text('')
            self.log(dict(role='coder', event='end', outcome='done', **spent))
            self.log(dict(role='check', event='end', outcome='broke'), dict(role='check', event='end', outcome='broke'), dict(role='check', event='end', outcome='broke'))
            self.assertTrue(review.exhausted(self.R), spent)
            review.returned(self.R, 'go on', 'abc')
            self.assertFalse(review.over_budget(self.R))

    def test_words_of_the_owner_never_shrink_what_is_left(self):
        self.reviewed(answer(finding('A', root='c'), finding('B', root='c'), finding('C', root='c')))
        review.returned(self.R, 'another way', 'abc')
        self.assertEqual(review.caps(self.R), (review.MAX_REVIEWS, review.MAX_REPAIRS))
        self.assertFalse(review.exhausted(self.R))

    def test_a_new_attempt_keeps_the_missing_evidence_and_revokes_stale_debt(self):
        unsure = {**answer(verdict='undecided'),
                  'criteria': [dict(id='AC-1', status='unchecked', evidence='integration unavailable')]}
        self.reviewed(unsure, unsure, unsure)
        (self.R / 'take-as-debt').touch()
        review.returned(self.R, 'Run integration with an available service', 'abc')
        self.assertIn('AC-1: integration unavailable', (self.R / 'notes').read_text())
        self.assertFalse((self.R / 'take-as-debt').exists())
        self.assertFalse(review.exhausted(self.R))

    def test_nothing_spent_stops_no_first_work(self):
        self.log(dict(role='tester', event='end', outcome='done', sec=10**6))
        self.assertFalse(review.exhausted(self.R))


class Gate(Work):
    def setUp(self):
        super().setUp()
        self.P = self.R / 'project'
        self.git = lambda *a: subprocess.check_output(['git', '-C', self.P, '-c', 'user.name=o', '-c', 'user.email=o@o', *a], text=True).strip()
        self.P.mkdir()
        self.git('init', '-q')
        self.git('commit', '--allow-empty', '-qm', 'base')
        (self.R / 'base').write_text(self.git('rev-parse', 'HEAD'))
        self.git('commit', '--allow-empty', '-qm', 'work')
        head = self.git('rev-parse', 'HEAD')
        (self.R / 'order.json').write_text(json.dumps({'order': {'path': 'task', 'task': 'x'}}))
        (self.R / 'verdict').write_text(json.dumps({'verdict': 'reject', 'version': head}))
        self.reviewed(*[{**answer(finding()), 'version': head, 'round': n} for n in (1, 2, 3)])

    def gate(self):
        return subprocess.run([sys.executable, Path(__file__).resolve().parents[1] / 'merge.py', 'w', 'gate'],
                              env={'PATH': '/usr/bin:/bin:/usr/local/bin', 'SHAPITO_HOME': str(self.home)}, capture_output=True, text=True)

    def test_undecided_with_missing_evidence_never_delivers_by_itself(self):
        head = self.git('rev-parse', 'HEAD')
        unsure = {**answer(verdict='undecided'), 'version': head,
                  'criteria': [dict(id='AC-1', status='unchecked', evidence='integration cannot run')]}
        (self.R / 'verdict').write_text(json.dumps({'verdict': 'undecided', 'version': head}))
        for copies in (1, 3):
            with self.subTest(copies=copies):
                self.reviewed(*[unsure] * copies)
                (self.R / 'take-as-debt').touch()  # even stale debt permission cannot accept missing proof
                out = self.gate()
                self.assertNotEqual(out.returncode, 0)
                self.assertIn('ESCALATED', out.stderr)
                self.assertIn('integration cannot run', out.stderr)
                self.assertEqual((self.R / 'escalated').read_text(), 'ESCALATED')
                self.assertFalse((self.R / 'approved-version').exists())
                self.assertFalse((self.R / 'delivered').exists())
                self.assertFalse(any(e.get('event') == 'accepted' for e in review.journal_of(self.R)))
        self.reviewed(*[unsure] * 3, {**answer(verdict='accept'), 'version': head})
        (self.R / 'verdict').write_text(json.dumps({'verdict': 'accept', 'version': head}))
        out = self.gate()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertFalse((self.R / 'escalated').exists())

    def test_a_spent_budget_accepts_nothing_with_a_blocking_defect(self):
        done = self.gate()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('ESCALATED', done.stderr)
        self.assertEqual((self.R / 'escalated').read_text(), 'ESCALATED')
        self.assertFalse((self.R / 'approved-version').exists())
        self.assertEqual(review.journal_of(self.R)[-1]['outcome'], 'ESCALATED')
        (self.R / 'take-as-debt').touch()
        done = self.gate()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse((self.R / 'escalated').exists())


class Risk(unittest.TestCase):
    def test_only_a_simple_task_goes_without_a_reviewer(self):
        import plan
        task = dict(result='The sum is rounded.', closes=['AC-1.1'], advances=[], keeps=[], touches=['calc'], risky=False,
                    check=[])
        lines = {'AC-1.1': 'AC-1.1 WHEN two numbers THEN the sum', 'AC-1.2': 'AC-1.2 the owner may delete a note'}
        self.assertFalse(plan.needs_review({}, task, lines))
        one = [dict(do='add 1 and 2', see='3', new=True)]
        task['check'] = one * 2
        self.assertFalse(plan.needs_review({}, task, lines))
        for words in ('read api_key from .env', 'the reset overwrites the base', 'the session cookie', 'run rm -rf', 'база перезаписывается', 'очистить таблицу'):
            self.assertTrue(plan.needs_review({}, {**task, 'result': words}, lines), words)
        for d, changed in (({}, dict(check=one)), ({}, dict(keeps=['AC-1.2'])), ({}, dict(risky=True)), ({'contract': [{'criterion': 'AC-1.1'}]}, {}), ({}, dict(closes=['AC-1.2'])),
                           ({}, dict(result='The API token is read from a file.')), ({}, dict(result='Старые записи удаляются.')),
                           ({}, dict(touches=['access rules'])), ({}, dict(check=[dict(do='log in without a password', see='refused', new=True)]))):
            self.assertTrue(plan.needs_review(d, {**task, **changed}, lines), changed)

    def test_the_switches_and_the_steps_they_open(self):
        import plan
        task = dict(risky=False, check=[])
        self.assertEqual(plan.switches(task, False), ['TESTER=no', 'REVIEW=no'])
        self.assertEqual(plan.switches({**task, 'risky': True}, True), ['TESTER=yes', 'REVIEW=yes'])
        factory = Path(__file__).resolve().parents[1]
        self.assertIn('*switches(x, looked)', (factory / 'plan.py').read_text())
        text = (factory / 'dags/path-task.yaml').read_text()
        met = {}
        with TemporaryDirectory() as home:
            (Path(home) / 'runs/w').mkdir(parents=True)
            (Path(home) / 'verdict.sh').write_text('#!/bin/sh\necho $SAID\n')
            (Path(home) / 'verdict.sh').chmod(0o755)
            for step in ('light', 'rounds'):
                condition = text.split(f'- id: {step}')[1].split('condition: "', 1)[1].split('"}]', 1)[0]
                for review_, said in (('yes', 'none'), ('no', 'accept'), ('no', 'reject')):
                    line = condition.replace('${REVIEW}', review_).replace('${RUN}', 'w').replace('@HOME@', home)
                    met[step, review_, said] = not subprocess.run(['sh', '-c', line], cwd=home, env={'SAID': said, 'PATH': '/usr/bin:/bin'}).returncode
        self.assertEqual([k for k, v in met.items() if v], [('light', 'no', 'accept'), ('light', 'no', 'reject'), ('rounds', 'yes', 'none'), ('rounds', 'no', 'reject')])


if __name__ == '__main__':
    unittest.main()
