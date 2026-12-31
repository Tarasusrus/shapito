"""Check what is read from recorded works and what the report writes, on made-up runs."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import map_report
from project_map import page, runs


def write_run(root, name, events, project=None, say=None):
    run = Path(root) / name
    run.mkdir()
    (run / 'journal.jsonl').write_text(''.join(json.dumps(event) + '\n' for event in events))
    if project is not None:
        (run / 'project-path').write_text(str(project))
    if say is not None:
        (run / 'order.json').write_text(json.dumps(dict(say=say)))
    return run


def start(at, role, program='codex'):
    return dict(event='start', at=at, role=role, program=program, run=f'{role}-{at}')


def end(at, role, outcome='done', sec=None, tokens=None):
    event = dict(event='end', at=at, role=role, outcome=outcome)
    if sec is not None:
        event.update(sec=sec)
    if tokens is not None:
        event.update(usage={'in': tokens[0], 'out': tokens[1], 'final': True})
    return event


class RecordedWorkTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def sessions(self, *events):
        write_run(self.root, 'job', events)
        sessions, _ = runs.read_journal(self.root / 'job' / 'journal.jsonl')
        return sessions

    def test_a_work_is_its_run_with_its_parts_and_tasks_only(self):
        write_run(self.root, 'job-1', [start(100, 'coder'), end(130, 'coder', sec=30, tokens=(7, 2))],
                  say='the whole')
        write_run(self.root, 'job-1-s1', [start(200, 'author-design')])
        write_run(self.root, 'job-1-s1-t2-1', [start(300, 'tester')], say='first try')
        write_run(self.root, 'job-1-s1-t2-2', [start(400, 'tester'), end(450, 'tester', sec=50)],
                  say='second try')
        write_run(self.root, 'job-10', [start(900, 'stranger')])
        work = runs.read_work(self.root, 'job-1')
        self.assertEqual([(s['part'], s['task'], s['say'], [x['at'] for x in s['sessions']])
                          for s in work['steps']],
                         [(None, None, 'the whole', [100]), ('1', None, '', [200]),
                          ('1', '2', 'second try', [300, 400])])
        self.assertEqual((work['say'], work['began'], work['elapsed']), ('the whole', 100, 350))
        first = work['steps'][0]['sessions'][0]
        self.assertEqual((first['seconds'], first['input'], first['output']), (30, 7, 2))

    def test_programs_are_told_from_agents(self):
        sessions = self.sessions(start(1, 'check', program='command'), start(2, 'acceptor'))
        self.assertEqual([s['agent'] for s in sessions], [False, True])

    def test_unreadable_lines_do_not_lose_the_rest(self):
        run = write_run(self.root, 'job', [start(1, 'coder')])
        with (run / 'journal.jsonl').open('a') as journal:
            journal.write('{broken\n[]\n' + json.dumps(end(3, 'coder', sec=2)) + '\n')
        sessions, _ = runs.read_journal(run / 'journal.jsonl')
        self.assertEqual(sessions[0]['seconds'], 2)

    def test_interrupted_session_keeps_its_tokens(self):
        sessions = self.sessions(
            start(1, 'coder'), dict(event='lost', at=50, role='coder', run='coder-1', usage={'in': 5, 'out': 1}),
            end(50, 'coder', 'refused'), start(51, 'coder'), end(60, 'coder', sec=9, tokens=(3, 1)))
        self.assertEqual([(s['outcome'], s['input']) for s in sessions], [('lost', 5), ('done', 3)])

    def test_the_first_measured_end_counts_and_an_end_without_measure_is_not_lost(self):
        sessions = self.sessions(
            start(1, 'coder'), end(9, 'coder', 'old-tests', sec=8), end(10, 'coder', 'done'),
            start(20, 'tester'), end(21, 'tester', 'stopped'), start(30, 'acceptor'))
        self.assertEqual([(s['outcome'], s['seconds']) for s in sessions],
                         [('old-tests', 8), ('stopped', None), ('no-end', None)])

    def record(self, session, line):
        folder = self.root / 'job' / session
        folder.mkdir(parents=True)
        (folder / 'events.jsonl').write_text(
            json.dumps({'event': 'output', 'from': 'program', 'line': json.dumps(line)}) + '\n')

    def kinds(self, session):
        return [session[kind] for kind in ('input', 'output', 'cached', 'cache_written', 'reasoning')]

    def test_an_old_journal_is_completed_from_the_record_and_not_changed(self):
        journal = write_run(self.root, 'job', [
            start(1, 'coder'), end(2, 'coder', sec=1, tokens=(100, 9)),
            start(3, 'tester'), end(4, 'tester', sec=1, tokens=(50, 5))]) / 'journal.jsonl'
        before = journal.read_bytes()
        self.record('coder-1', {'type': 'turn.completed', 'usage': {
            'input_tokens': 777, 'output_tokens': 7, 'cached_input_tokens': 80, 'reasoning_output_tokens': 0}})
        sessions, _ = runs.read_journal(journal)
        self.assertEqual([self.kinds(s) for s in sessions], [[100, 9, 80, None, 0], [50, 5, None, None, None]])
        self.assertEqual(journal.read_bytes(), before)

    def test_a_damaged_record_leaves_the_kinds_unknown(self):
        write_run(self.root, 'job', [start(1, 'coder'), end(2, 'coder', sec=1, tokens=(100, 9))])
        self.record('coder-1', {'type': 'result', 'usage': None})
        sessions, _ = runs.read_journal(self.root / 'job' / 'journal.jsonl')
        self.assertEqual(self.kinds(sessions[0]), [100, 9, None, None, None])

    def test_what_the_journal_names_is_not_read_again(self):
        write_run(self.root, 'job', [start(1, 'coder'), dict(event='end', at=2, role='coder', outcome='done', sec=1,
                                     usage={'in': 9, 'out': 3, 'final': True, 'cached': 0})])
        self.record('coder-1', {'type': 'turn.completed', 'usage': {
            'input_tokens': 9, 'output_tokens': 3, 'cached_input_tokens': 5}})
        sessions, _ = runs.read_journal(self.root / 'job' / 'journal.jsonl')
        self.assertEqual(self.kinds(sessions[0]), [9, 3, 0, None, None])

    def test_only_works_on_this_project_come_newest_first(self):
        for number, (name, project) in enumerate([('a-1', '/p'), ('a-1-s1', '/p'), ('b-1', '/other'), ('c-1', '/p')]):
            run = write_run(self.root, name, [start(number + 1, 'coder')], project=project)
            os.utime(run / 'journal.jsonl', (number + 1, number + 1))
        write_run(self.root, 'empty-1', [], project='/p')
        works = runs.project_works(Path('/p'), self.root)
        self.assertEqual([(work['name'], len(work['steps'])) for work in works], [('c-1', 1), ('a-1', 2)])
        self.assertEqual(runs.project_works(Path('/p'), self.root / 'absent'), [])

    def test_a_late_word_does_not_make_an_old_work_the_newest(self):
        write_run(self.root, 'old-1', [start(1, 'coder'), *(dict(event=kind, at=900, role='owner') for kind in runs.LATER)],
                  project='/p')
        write_run(self.root, 'new-1', [start(2, 'coder')], project='/p')
        os.utime(self.root / 'new-1' / 'journal.jsonl', (1, 1))
        self.assertEqual([work['name'] for work in runs.project_works(Path('/p'), self.root)], ['new-1', 'old-1'])

    def test_a_damaged_work_does_not_hide_the_others(self):
        write_run(self.root, 'good-1', [start(1, 'coder')], project='/p')
        write_run(self.root, 'bad-1', [dict(event='start', role='coder')], project='/p')
        self.assertEqual([work['name'] for work in runs.project_works(Path('/p'), self.root)], ['good-1'])

    def test_works_without_sessions_do_not_take_the_places_of_others(self):
        for number in range(12):
            events = [start(number, 'coder')] if number < 2 else [dict(event='order', at=number)]
            run = write_run(self.root, f'w{number}-1', events, project='/p')
            os.utime(run / 'journal.jsonl', (number, number))
        self.assertEqual([work['name'] for work in runs.project_works(Path('/p'), self.root)], ['w1-1', 'w0-1'])

    def test_a_work_without_sessions_still_knows_its_time(self):
        write_run(self.root, 'job', [dict(event='order', at=500), dict(event='end', at=530, role='x')])
        work = runs.read_work(self.root, 'job')
        self.assertEqual((work['steps'], work['began'], work['elapsed']), ([], 500, 30))

    def test_a_late_yes_does_not_make_the_work_longer(self):
        write_run(self.root, 'job', [start(100, 'coder'), end(130, 'coder', sec=30),
                                     *(dict(event=kind, at=900000, role='owner') for kind in runs.LATER)])
        self.assertEqual(runs.read_work(self.root, 'job')['elapsed'], 30)

    def test_wrong_run_path_is_an_error(self):
        with self.assertRaises(SystemExit):
            map_report.recorded_work(self.root / 'typo')

    def test_uncommitted_changes_are_named(self):
        git = ['git', '-C', self.root, '-c', 'user.name=o', '-c', 'user.email=o@o']
        source = self.root / 'a.py'
        source.write_text('1')
        for command in (['init', '-q'], ['add', '.'], ['commit', '-qm', 'one']):
            subprocess.run(git + command, check=True)
        self.assertNotIn('с правками', map_report.describe_revision(self.root))
        source.write_text('22')
        self.assertIn('с правками', map_report.describe_revision(self.root))


class SnapshotTests(unittest.TestCase):
    def test_a_snapshot_has_python_links_lines_unparsed_files_and_works_of_the_checkout(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve() / 'project'
        (root / 'app').mkdir(parents=True)
        for name, text in (('app/run.py', 'import place\n\n'), ('app/place.py', 'x = 1\n'),
                           ('app/broken.py', 'def (\n'), ('app/test_run.py', 'import run\n')):
            (root / name).write_text(text)
        for command in (['init', '-q'], ['add', '.']):
            subprocess.run(['git', '-C', root, *command], check=True)
        home = Path(folder.name) / 'home'
        (home / 'runs').mkdir(parents=True)
        write_run(home / 'runs', 'mine-1', [start(1, 'coder')], project=root)
        write_run(home / 'runs', 'other-1', [start(1, 'coder')], project='/other')
        with patch.dict(os.environ, SHAPITO_HOME=str(home)):
            snapshot = map_report.project_snapshot(root, None, Path(folder.name) / 'log')
        self.assertEqual(snapshot['project'], 'project')
        self.assertEqual(snapshot['links'], [dict(source='app/run.py', target='app/place.py')])
        self.assertEqual(snapshot['lines'], {'app/broken.py': 1, 'app/place.py': 1, 'app/run.py': 2})
        self.assertEqual(snapshot['issues'], [dict(path='app/broken.py', stage='parse', reason='syntax-error')])
        self.assertFalse(snapshot['complete'])
        self.assertEqual([work['name'] for work in snapshot['works']], ['mine-1'])


class ReportPageTests(unittest.TestCase):
    def test_the_report_is_one_file_and_its_data_cannot_close_the_script(self):
        html = page.report(dict(project='</script><b>'))
        self.assertNotIn('</script><b>', html)
        self.assertNotIn('src="/', html)
        self.assertNotIn('href="/', html)
        self.assertIn('showReport({"project": "\\u003c/script>\\u003cb>"})', html)


if __name__ == '__main__':
    unittest.main()
