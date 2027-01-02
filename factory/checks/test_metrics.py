"""The metrics of acceptance from made-up journals."""

import contextlib
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import metrics


def launch(role, at, sec, program='codex', model='m-1', tokens=100, **more):
    usage = {} if tokens is None else {'usage': {'in': tokens, 'out': 10, 'cached': 5, 'final': True}}
    return [dict(at=at, role=role, event='start', program=program, model=model, **more),
            dict(at=at + sec, role=role, event='end', outcome='done', sec=sec, **usage)]


def review(verdict, *ids):
    return dict(verdict=verdict, findings=[{'id': i} for i in ids])


class MetricsTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.runs = Path(scratch.name)

    def write(self, name, events, reviews=()):
        run = self.runs / name
        run.mkdir()
        (run / 'journal.jsonl').write_text(''.join(json.dumps(e) + '\n' for e in events) + '{"cut')
        (run / 'reviews.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in reviews))

    def sample(self):
        self.write('w-s1-t1-1', [dict(at=0, role='shapito', event='effort', level='strict'),
                                 *launch('tester', 0, 60), *launch('coder', 60, 300),
                                 *launch('check', 360, 30, 'command', 'command', None), *launch('acceptor', 390, 120),
                                 *launch('coder', 510, 90, repair=1), *launch('acceptor', 600, 100),
                                 dict(at=700, role='shapito', event='accepted', verdict='accept', size={'files': 2, 'added': 40})],
                   [review('reject', 'A', 'B'), review('accept', 'B', 'C')])
        self.write('w-s1-t2-1', [*launch('coder', 1000, 100, tokens=None), *launch('acceptor', 1100, 50),
                                 dict(at=1200, role='shapito', event='review-limit'),
                                 dict(at=1200, role='shapito', event='accepted', verdict='reject')], [review('reject', 'A')])
        self.write('w-s1', [*launch('author-tasks', 0, 30, 'claude', 'c-1'), *launch('acceptor', 1300, 200),
                            dict(at=1600, role='owner', event='accepted', verdict='accept')], [review('accept')])
        self.write('talk-1', [*launch('author-goal', 0, 30)])

    def units(self, **options):
        return {u['name']: u for u in metrics.collect(self.runs, **options)}

    def test_time_is_split_by_phase_and_tasks_are_apart_from_parts(self):
        self.sample()
        units = self.units()
        self.assertEqual(sorted(units), ['w-s1', 'w-s1-t1', 'w-s1-t2'])
        first = units['w-s1-t1']
        self.assertEqual(first['seconds'], dict(implementation=300, testing=90, review=220, rework=90, planning=0))
        self.assertEqual((first['lead_sec'], first['reviews'], first['first_pass'], first['escalated']), (700, 2, False, False))
        self.assertEqual((first['new_findings'], first['repeated_findings']), (1, 1))
        self.assertEqual((first['level'], first['models'], first['size']['added']), ('strict', ['m-1'], 40))
        part = units['w-s1']
        self.assertEqual((part['kind'], part['lead_sec'], part['reviews'], part['first_pass']), ('part', 1600, 1, True))
        self.assertEqual(part['seconds']['review'], 220 + 50 + 200)
        self.assertEqual(part['seconds']['planning'], 30)

    def test_tries_of_one_task_are_one_task(self):
        self.write('w-s1-t1-1', launch('coder', 0, 10))
        self.write('w-s1-t1-2', [*launch('coder', 100, 20), dict(at=200, role='shapito', event='accepted')])
        unit = self.units()['w-s1-t1']
        self.assertEqual((unit['lead_sec'], unit['seconds']['implementation']), (200, 30))

    def test_summary(self):
        self.sample()
        s = metrics.summary([u for u in self.units().values() if u['kind'] == 'task'])
        self.assertEqual((s['units'], s['accepted'], s['lead_sec_p50'], s['lead_sec_p95']), (2, 2, 200, 700))
        self.assertEqual((s['review_rounds'], s['first_pass_yield'], s['escalation_rate']), (1.5, 0, .5))
        self.assertAlmostEqual(s['late_finding_rate'], .5)
        self.assertEqual(s['tokens_per_accepted']['in'], 300)
        self.assertEqual(s['launches_without_count'], 1)

    def test_unknown_is_not_zero(self):
        s = metrics.summary([])
        for key in ('lead_sec_p50', 'review_ratio', 'review_rounds', 'first_pass_yield', 'late_finding_rate',
                    'scope_expansion_rate', 'escaped_defects', 'escalation_rate', 'tokens_per_accepted'):
            self.assertIsNone(s[key], key)
        self.assertEqual(metrics.text('Задачи', s).count('неизвестно'), 11)

    def test_later_words_and_lost_launches_are_no_work(self):
        self.write('w-s1-t1-1', [dict(at=0, role='coder', event='start', program='codex', model='m'),
                                 dict(at=50000, role='coder', event='lost'), *launch('coder', 50000, 10, tokens=None),
                                 dict(at=50100, role='shapito', event='accepted'),
                                 dict(at=900000, role='owner', event='escaped', why='broke\u2028later')])
        unit = self.units()['w-s1-t1']
        self.assertEqual((unit['lead_sec'], unit['busy_sec'], unit['launches_without_time'], unit['escaped']), (50100, 10, 1, 1))

    def test_old_runs_and_work_stopped_at_the_limit(self):
        self.write('old-1', launch('coder', 0, 10))
        (self.runs / 'old-1' / 'delivered').write_text('x')
        self.write('w-s1-t1-10', [*launch('acceptor', 100, 5), dict(at=200, role='coder', event='end', outcome='review-limit')], [review('accept')])
        self.write('w-s1-t1-2', launch('acceptor', 10, 5), [review('reject')])
        with (self.runs / 'w-s1-t1-2' / 'journal.jsonl').open('ab') as stream:
            stream.write('\nж'.encode()[:-1])
        units = self.units()
        self.assertEqual((units['old-1']['accepted'], units['old-1']['lead_sec']), (True, 10))
        self.assertEqual((units['w-s1-t1']['escalated'], units['w-s1-t1']['accepted']), (True, False))
        self.write('w-s1-t1-11', [dict(at=300, role='shapito', event='accepted')])
        self.assertFalse(self.units()['w-s1-t1']['first_pass'])

    def test_code_work_that_stopped_before_the_coder_counts(self):
        self.write('light-1', launch('tester', 0, 10))
        (self.runs / 'light-1' / 'order.json').write_text(json.dumps({'order': {'path': 'light'}}))
        self.assertEqual(self.units()['light-1']['kind'], 'task')
        with self.assertRaises(SystemExit):
            metrics.collect(self.runs / 'absent')

    def test_until_cuts_what_came_later(self):
        self.sample()
        units = self.units(until=600)
        self.assertEqual((units['w-s1-t1']['accepted'], units['w-s1-t1']['reviews']), (False, 1))
        self.assertNotIn('w-s1-t2', units)

    def test_command_reads_and_changes_nothing(self):
        self.sample()
        before = {p: p.read_bytes() for p in self.runs.rglob('*') if p.is_file()}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            metrics.main(['--runs', str(self.runs), '--units'])
        self.assertIn('Части: 1, принято 1', out.getvalue())
        self.assertIn('w-s1-t1  уровень strict, файлов 2, +40', out.getvalue())
        self.assertEqual(before, {p: p.read_bytes() for p in self.runs.rglob('*') if p.is_file()})


if __name__ == '__main__':
    unittest.main()
