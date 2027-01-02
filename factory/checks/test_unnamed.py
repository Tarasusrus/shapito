"""A changed test that the notes do not name: the work is kept and only the words are asked again. No sandbox, no model."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

FACTORY = Path(__file__).resolve().parents[1]

# Stands for the sandbox with the agent: does what plan.json says and leaves what a real run leaves.
RECORDER = '''
import json, pathlib, shutil, subprocess, sys, tempfile
order = json.load(sys.stdin); argv = order['argv']; home = pathlib.Path(__file__).parents[1]
job = pathlib.Path(argv[argv.index('--copy-dir') + 1].rsplit(':', 1)[0]); out = pathlib.Path(argv[argv.index('--mount-dir') + 1].rsplit(':', 1)[0])
plan = json.loads((home / 'plan.json').read_text())
with open(home / 'seen.jsonl', 'a') as f: f.write((job / 'job.json').read_text() + '\\n')
with tempfile.TemporaryDirectory() as d:
    src = pathlib.Path(d) / 'src'; shutil.copytree(job / 'src', src)
    g = lambda *a: subprocess.run(['git', '-C', src, '-c', 'user.name=x', '-c', 'user.email=x@x', *a], capture_output=True, check=True).stdout
    g('init', '-q'); g('add', '-A'); g('commit', '-qm', 's', '--allow-empty')
    for name, text in plan['edits'].items():
        if text is None: (src / name).unlink()
        else: (src / name).parent.mkdir(parents=True, exist_ok=True); (src / name).write_text(text)
    g('add', '-A')
    (out / 'patch').write_bytes(g('diff', '--cached', '--binary', '--no-renames'))
(out / 'end.json').write_text(json.dumps(dict(rc=0, files=list(plan['edits']), deleted=[n for n, t in plan['edits'].items() if t is None], tree='T')))
(out / 'receipts.jsonl').write_text(json.dumps(dict(stage='tests', receipt='feedfeedfeedfeed', tree='T', rc=1)) + '\\n')
if plan['notes']: (out / 'notes.md').write_text(plan['notes'])
keep = pathlib.Path(order['dir']); keep.mkdir(parents=True)
say = [dict(type='assistant', message=dict(id='m', content=[dict(type='tool_use', id='t', name=plan['tool'], input={})])),
       dict(type='result', result='receipt tests: feedfeedfeedfeed', usage=dict(input_tokens=1, output_tokens=1))]
events = [{'at': 'now', 'from': 'program', 'event': 'output', 'line': json.dumps(x)} for x in say] + [{'at': 'now', 'from': 'factory', 'event': 'end'}]
(keep / 'events.jsonl').write_text(''.join(json.dumps(x) + '\\n' for x in events))
'''

# Stands for the Archivist: every source is as registered.
PASSPORTS = '''
import json, pathlib, sys
print(json.dumps(dict(id='P', revision=1, body=pathlib.Path(sys.argv[-1]).read_text().split('---\\n', 2)[-1])))
'''

OLD = ('a/test_top.py', 'a/test_one.py', 'b/test_one.py', 'test_my.py')


class UnnamedTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name).resolve()
        self.run_dir = self.home / 'runs' / 'sample'
        self.project = self.run_dir / 'project'
        (self.home / 'bin').mkdir()
        for name, text in (('recorder', f'#!{sys.executable}\n{RECORDER}'), ('msb', '#!/bin/sh\n'), ('shapito', f'#!{sys.executable}\n{PASSPORTS}')):
            (self.home / 'bin' / name).write_text(text)
            (self.home / 'bin' / name).chmod(0o755)
        (self.home / 'sandbox').write_text('none')
        for name in OLD:
            (self.project / name).parent.mkdir(parents=True, exist_ok=True)
            (self.project / name).write_text('old\n')
        self.git('init', '-q')
        self.commit('start')
        (self.run_dir / 'base').write_text(self.git('rev-parse', 'HEAD'))

    def git(self, *args):
        return subprocess.check_output(['git', '-C', self.project, '-c', 'user.name=o', '-c', 'user.email=o@example.invalid', *args], text=True).strip()

    def commit(self, subject):
        self.git('add', '-A')
        self.git('commit', '-qm', subject)

    def step(self, edits, notes, role='tester'):
        tool = json.loads((FACTORY / 'tools.json').read_text())['run']['claude'][0]
        (self.home / 'plan.json').write_text(json.dumps(dict(edits=edits, notes=notes, tool=tool)))
        done = subprocess.run([sys.executable, FACTORY / 'step.py', 'sample', role, 'Write the tests', '--plan', self.home / 'plan.json'],
                              env={**os.environ, 'SHAPITO_HOME': str(self.home)}, capture_output=True, text=True)
        self.assertTrue(done.stdout, done.stderr)
        return done.returncode, json.loads(done.stdout)

    def seen(self):
        return json.loads((self.home / 'seen.jsonl').read_text().splitlines()[-1])

    def test_a_short_name_that_one_file_has_is_enough(self):
        code, said = self.step({'a/test_top.py': 'new\n'}, '`test_top.py` demands the new words')
        self.assertEqual((code, said['outcome']), (0, 'done'), said)

    def test_a_name_of_two_files_or_of_another_file_does_not_count(self):
        for file, notes in (('a/test_one.py', '`test_one.py` is new'), ('a/test_top.py', 'test_top.py.bak, my_test_top.py and other/test_top.py are new'),
                            ('test_my.py', 'not_test_my.py is new')):
            with self.subTest(notes=notes):
                code, said = self.step({file: 'new\n'}, notes)
                self.assertEqual((code, said['outcome']), (7, 'unnamed'), said)
                (self.run_dir / 'unnamed-tester.json').unlink()

    def test_the_kept_work_is_taken_when_only_the_words_come(self):
        self.assertEqual(self.step({'a/test_one.py': 'new\n', 'test_added.py': 'x\n'}, 'I changed a test')[0], 7)
        patch = (self.run_dir / 'unnamed-tester.patch').read_bytes()
        code, said = self.step({'a/test_top.py': 'meddled\n'}, '`a/test_one.py` demands the new words')
        self.assertEqual((code, said['outcome']), (0, 'done'), said)
        job = self.seen()
        for words in ('name each one', '- a/test_one.py', '+new'):
            self.assertIn(words, job['task'])
        self.assertNotIn('Write the tests', job['task'])
        self.assertEqual(job['stages'], {})
        self.assertEqual(self.git('diff', '--binary', '--no-renames', 'HEAD~1').strip(), patch.decode().strip())
        self.assertEqual((self.project / 'a/test_top.py').read_text(), 'old\n')
        self.assertIn('I changed a test', (self.run_dir / 'notes-tester.md').read_text())
        self.assertFalse((self.run_dir / 'unnamed-tester.json').exists())

    def test_the_path_as_the_agent_sees_it_is_the_whole_name(self):
        for notes in ('/work/a/test_one.py is new', './a/test_one.py is new'):
            self.assertTrue(self.step({'a/test_one.py': notes + '\n'}, notes)[0] == 0, notes)

    def test_new_words_to_the_role_drop_the_kept_work(self):
        self.assertEqual(self.step({'a/test_one.py': 'new\n'}, '')[0], 7)
        (self.run_dir / 'owner-said.md').write_text('Do it otherwise')
        self.assertEqual(self.step({'a/test_top.py': 'new\n'}, '`a/test_top.py` is new')[0], 0)
        self.assertIn('Write the tests', self.seen()['task'])

    def test_a_test_in_another_encoding_is_asked_about_too(self):
        (self.project / 'a/test_one.py').write_bytes(b'caf\xe9\n')
        self.commit('latin')
        self.assertEqual(self.step({'a/test_one.py': 'new\n'}, '')[0], 7)
        self.assertEqual(self.step({}, '`a/test_one.py` is new')[0], 0)

    def test_without_the_words_the_work_does_not_pass_and_stays(self):
        for _ in range(3):
            code, _said = self.step({'a/test_one.py': 'new\n'}, 'I changed a test')
            self.assertEqual(code, 7)
        self.assertTrue((self.run_dir / 'unnamed-tester.patch').stat().st_size)
        self.assertEqual((self.project / 'a/test_one.py').read_text(), 'old\n')
        self.assertEqual(self.step({'a/test_one.py': 'new\n'}, '`a/test_one.py` is new')[0], 0)
        self.assertIn('Write the tests', self.seen()['task'])  # asked in vain: the work is done anew

    def test_kept_work_is_not_put_on_another_version(self):
        self.assertEqual(self.step({'a/test_one.py': 'new\n'}, '')[0], 7)
        (self.project / 'later.txt').write_text('x\n')
        self.commit('later')
        self.assertEqual(self.step({'a/test_top.py': 'new\n'}, '`a/test_top.py` is new')[0], 0)
        self.assertIn('Write the tests', self.seen()['task'])
        self.assertEqual((self.project / 'a/test_one.py').read_text(), 'old\n')

    def test_the_next_run_reads_why_the_work_was_refused(self):
        (self.run_dir / 'verdict').write_text('as it was')
        self.assertEqual(self.step({'code.py': 'x\n'}, '')[0], 4)
        self.assertEqual(self.step({'a/test_top.py': 'new\n'}, '`a/test_top.py` is new')[0], 0)
        self.assertIn('outside the role', self.seen()['task'])
        self.assertEqual((self.run_dir / 'verdict').read_text(), 'as it was')
        self.assertFalse((self.run_dir / 'notes').exists())

    def test_the_old_tests_are_asked_again_the_same_way(self):
        self.assertEqual(self.step({'a/test_one.py': 'new\n'}, '', 'tester-old')[0], 7)
        self.assertEqual(self.step({}, '`a/test_one.py` is new', 'tester-old')[0], 0)
        for name, role in (('round', 'tester-old'), ('round-light', 'tester-old'), ('path-task', 'tester'), ('path-strict', 'tester')):
            text = (FACTORY / 'dags' / f'{name}.yaml').read_text()
            step = text[text.index('} ' + role + '\n'):]
            self.assertIn('exit_code: [3, 7]', step.split('- id:')[0], name)


if __name__ == '__main__':
    unittest.main()
