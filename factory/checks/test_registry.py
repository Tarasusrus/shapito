"""The registry of findings: what may not return the work, what is written down and what the next reviewer hears."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import registry
import review


def finding(identifier='F1', score=3, case='constructed', root='r', **more):
    return dict(id=identifier, criterion_id='AC-1', kind='defect', score=score, area='edges', case=case, origin='introduced',
                base_result='On base: works', title='Finding ' + identifier, impact='Effect.', root=root, harm=None, reopens=None,
                reproduction=dict(steps='Run it.', expected='E.', actual='A.'), owner_note=None, **more)


def answer(*findings, verdict='reject'):
    return dict(verdict=verdict, receipt='r', criteria=[dict(id='AC-1', status='met', evidence='e')],
                findings=list(findings), owner='Summary.')


def judged(a, previous=(), debt=(), contract=''):
    error = review.validate(a, (list(previous), list(debt), contract))
    assert not error, error
    return a


class RegistryTests(unittest.TestCase):
    def test_a_new_scenario_after_the_first_round_does_not_return_the_work(self):
        first = judged(answer(finding('F1', case='required')))
        late = judged(answer(finding('F2', 2, 'constructed', 'other')), [first])
        self.assertEqual((late['verdict'], review.blockers(late)), ('accept', []))
        self.assertIn('after the first round', late['findings'][0]['late'])
        for f in (finding('F1', 2), finding('F2', 2, 'constructed', 'r'), finding('F2', 3, 'recorded', 'other')):
            self.assertEqual(judged(answer(f), [first])['verdict'], 'reject', f)
        self.assertEqual(judged(answer(finding('F2', 2, 'constructed', 'other')))['verdict'], 'reject')  # the first round

    def test_confirmed_harm_returns_the_work_in_any_round(self):
        first = judged(answer(finding('F1', case='required')))
        debt = registry.add([], [finding('F2', 9, root='other')], 'w-s1', '')
        for harm in registry.HARMS:
            got = judged(answer({**finding('F2', 9, root='other'), 'harm': harm}), [first], debt)
            self.assertEqual((got['verdict'], got['findings'][0]['score']), ('reject', 4), harm)
        self.assertTrue(review.validate(answer({**finding(), 'harm': 'slow'})))

    def test_what_is_in_the_registry_returns_the_work_only_with_something_new(self):
        debt = registry.add([], [finding('F1', 3, root='r')], 'w-s1', 'c1')
        again = finding('F9', 2, 'recorded', 'r')
        debt[0]['score'] = 2
        self.assertEqual(judged(answer(dict(again)), debt=debt, contract='c1')['verdict'], 'accept')
        self.assertEqual(judged(answer({**again, 'reopens': 'yes'}), debt=debt, contract='c1')['verdict'], 'accept')  # no such number
        for changed, contract in (({**again, 'reopens': 'D-1'}, 'c1'), (dict(again), 'c2'), ({**again, 'score': 1}, 'c1'), ({**again, 'case': 'required'}, 'c1')):
            self.assertEqual(judged(answer(changed), debt=debt, contract=contract)['verdict'], 'reject', (changed, contract))

    def test_one_cause_is_one_entry_and_proof_is_counted_apart(self):
        entries = registry.add([], [finding('F1', 7), finding('F2', 6, 'recorded'), finding('F3', 8, root='s'),
                                    dict(id='I', criterion_id=None, kind='suggestion', title='Idea', impact='x', reproduction=None)], 'w-s1', '')
        self.assertEqual([(e['n'], e['score'], e['proven']) for e in entries],
                         [('D-1', 6, 'confirmed'), ('D-2', 8, 'hypothetical'), ('D-3', 10, 'idea')])
        self.assertEqual(registry.add(entries, [finding('F1', 7)], 'w-s1', ''), entries)  # delivered twice
        text = registry.render(entries)
        for words in ('Подтверждённые дефекты (1)', 'Гипотетические риски (1)', 'Будущие доработки (1)', 'w-s1', 'Воспроизвести: Run it.'):
            self.assertIn(words, text)

    def test_causes_stay_apart_and_the_part_may_return_what_its_tasks_left(self):
        entries = registry.add([], [finding('F1', 2, root='parser')], 'w-s1-t1-1', '')
        self.assertFalse(registry.same(entries[0], {'root': 'exporter', 'title': 'Finding F1'}))
        self.assertEqual(registry.closed(entries, 'w-s1'), entries)
        left = finding('F2', 2, root='x')
        entries = registry.add(entries, [left], 'w-s1-t2-1', '', [left])
        self.assertEqual([e['root'] for e in registry.closed(entries, 'w-s1')], ['parser'])
        self.assertEqual(len(registry.closed(entries, 'w-s2')), 2)

    def test_the_file_is_found_again_and_a_broken_one_is_not_written_over(self):
        with TemporaryDirectory() as t:
            project = Path(t)
            subprocess.check_call(['git', '-C', t, 'init', '-q'])
            self.assertEqual(registry.load(project), [])
            entries = registry.add([], [finding('F1', 7)], 'w', '')
            path = registry.where(project)
            path.parent.mkdir(parents=True)
            path.write_text(registry.render(entries))
            self.assertEqual((registry.where(project), registry.load(project)), (path, entries))
            path.write_text('edited by hand')
            with self.assertRaises(registry.Broken):
                registry.load(project)

    def test_a_cause_with_three_cases_is_named(self):
        entries = registry.add([], [finding('F1', 7), finding('F2', 7)], 'w-s1', '')
        self.assertEqual(registry.repeated(entries), '')
        again = {**finding('F2', 7), 'title': 'The same in other words'}
        self.assertEqual(registry.repeated(registry.add(entries, [again], 'w-s1', '')), '')
        entries = registry.add(entries, [finding('F3', 7), finding('F4', 7, root='s')], 'w-s2', '')
        self.assertEqual(registry.repeated(entries), '- r: Finding F1; Finding F2; Finding F3')
        self.assertIn('пора менять подход', registry.render(entries))
        self.assertEqual(registry.repeated([dict(root='r', title='old entry')]), '')

    def test_old_reviews_are_read(self):
        old = finding(score=2)
        for name in ('root', 'harm', 'reopens'):
            del old[name]
        self.assertEqual(judged(answer(dict(old)))['verdict'], 'reject')
        debt = registry.add([], [old], 'w', '')
        self.assertEqual(judged(answer(finding(score=2, root=None)), debt=debt)['verdict'], 'accept')  # the same title

    def test_the_delivered_branch_carries_the_registry(self):
        with TemporaryDirectory() as home:
            home = Path(home).resolve()
            R, P = home / 'runs' / 'w', home / 'owner'
            git = lambda at, *a: subprocess.check_output(['git', '-C', at, '-c', 'user.name=o', '-c', 'user.email=o@o', *a], text=True).strip()
            P.mkdir(parents=True), R.mkdir(parents=True)
            git(P, 'init', '-q'), git(P, 'commit', '--allow-empty', '-qm', 'base')
            git(home, 'clone', '-q', str(P), str(R / 'project'))
            base = git(P, 'rev-parse', 'HEAD')
            git(R / 'project', 'commit', '--allow-empty', '-qm', 'work')
            head = git(R / 'project', 'rev-parse', 'HEAD')
            kept = judged(answer(finding('F1', 7), verdict='accept'))
            files = {'base': base, 'project-path': str(P), 'approved-version': head, 'approved-head': head,
                     'verdict': json.dumps(dict(verdict='accept', version=head)),
                     'order.json': json.dumps(dict(order=dict(path='task', task='Do it'), say='Done')),
                     'reviews.jsonl': json.dumps({**kept, 'round': 1, 'version': head}) + '\n', 'journal.jsonl': ''}
            for name, value in files.items():
                (R / name).write_text(value)
            done = subprocess.run([sys.executable, Path(__file__).resolve().parents[1] / 'merge.py', 'w', 'deliver'],
                                  env={'PATH': '/usr/bin:/bin:/usr/local/bin', 'SHAPITO_HOME': str(home)}, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn('Finding F1', git(P, 'show', 'shapito/w:docs/shapito/debt.md'))
            self.assertEqual(git(P, 'rev-parse', 'shapito/w~1'), base)
            self.assertEqual(registry.load(R / 'project'), [])  # the checked version itself is not changed
            self.assertNotIn('"open"', git(P, 'show', 'shapito/w:docs/shapito/debt.md'))
            old = judged(answer({**finding('F2', 2), 'origin': 'existing', 'owner_note': 'n'}, verdict='accept'))
            (R / 'reviews.jsonl').write_text(json.dumps({**old, 'round': 1, 'version': head}) + '\n')
            git(P, 'branch', '-qD', 'shapito/w'), (R / 'delivered').unlink()
            done = subprocess.run([sys.executable, Path(__file__).resolve().parents[1] / 'merge.py', 'w', 'deliver'],
                                  env={'PATH': '/usr/bin:/bin:/usr/local/bin', 'SHAPITO_HOME': str(home)}, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn('"open": true', git(P, 'show', 'shapito/w:docs/shapito/debt.md'))  # the part checks it again


if __name__ == '__main__':
    unittest.main()
