"""The run of the checks itself: a set that hangs is stopped with all it started, heavy sets wait for a release and go singly, nothing is released unchecked."""
import json, os, pathlib, re, shutil, signal, subprocess, sys, tempfile, time, unittest
C = pathlib.Path(__file__).resolve().parent; TOP = C.parent.parent; sys.path.insert(0, str(C)); import touched
HEAVY = touched.T['heavy']
# leaves a child in a session of its own whose parent is gone, as Dagu does, and one that is still in the family; then hangs or not
HANG = '''import subprocess, sys, time
nap = [sys.executable, '-c', 'import time; time.sleep(60)']
subprocess.run([sys.executable, '-c', 'import subprocess, sys; subprocess.Popen(sys.argv[1:], start_new_session=True)', *nap, sys.argv[1]])
subprocess.Popen([*nap, 'family-' + sys.argv[2]], start_new_session=True); print('LAST-WORDS', flush=True); time.sleep(60)'''
def alive(word): return [l for l in subprocess.run(['ps', '-axo', 'pid=,command='], capture_output=True, text=True).stdout.splitlines() if word in l]
class Limited(unittest.TestCase):
    def setUp(self):
        self.t = pathlib.Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, self.t)
        self.mark = f'c{os.getpid() % 10**6:06}x'; self.word = self.t.name; self.out = self.t / 'set'
    def start(self, seconds): return subprocess.Popen([sys.executable, C / 'limited.py', self.out, str(seconds), sys.executable, '-c', HANG, self.mark, self.word])
    def gone(self):
        self.assertEqual((alive(self.mark), alive('family-' + self.word)), ([], []))
    def test_a_set_that_hangs_is_stopped_with_all_it_started(self):
        self.start(2).wait(30)
        self.assertEqual(self.out.read_text(), 'LAST-WORDS\n')
        self.assertEqual((self.t / 'set.rc').read_text(), '124\n'); self.assertTrue((self.t / 'set.slow').exists()); self.gone()
    def test_whoever_stops_the_checks_stops_the_set(self):
        for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            with self.subTest(s):
                self.out.unlink(missing_ok=True); p = self.start(60)
                for _ in range(100):
                    if self.out.exists() and self.out.read_text(): break
                    time.sleep(.1)
                self.assertTrue(alive(self.mark)); p.send_signal(s); p.wait(30)
                self.assertEqual((self.t / 'set.rc').read_text(), '130\n'); self.assertFalse((self.t / 'set.slow').exists()); self.gone()
    def test_the_exit_code_of_a_set_is_kept(self):
        for rc in (0, 3):
            subprocess.run([sys.executable, C / 'limited.py', self.out, '20', 'sh', '-c', f'exit {rc}'])
            self.assertEqual((self.t / 'set.rc').read_text(), f'{rc}\n'); self.assertFalse((self.t / 'set.slow').exists())
class Run(unittest.TestCase):
    """The real run.sh in a repository where every set is a stub that says when it began and ended."""
    def setUp(self):
        self.t = pathlib.Path(tempfile.mkdtemp()).resolve(); self.addCleanup(shutil.rmtree, self.t); self.p = p = self.t / 'repo'; (p / 'factory/checks').mkdir(parents=True); (p / 'tools').mkdir(); (p / 'shapito').mkdir(); (self.t / 'bin').mkdir()
        for n in ('touched.py', 'touched.json', 'limited.py'): shutil.copy(C / n, p / 'factory/checks')
        shutil.copy(TOP / 'tools/release.sh', p / 'tools')
        real = (C / 'run.sh').read_text(); assert real.count('$m "$@"') == 1; (p / 'factory/checks/run.sh').write_text(real.replace('$m "$@"', '$m bash "$C/stub.sh" $n'))
        (p / 'factory/checks/stub.sh').write_text('echo "$1 begins" >> "$LOG"; sleep ${NAP:-.05}; [ -z "$EDITS" ] || echo x >> "$EDITS"; echo "$1 ends" >> "$LOG"; [ "$1" != "$FAILS" ]\n')
        (p / 'factory/place.py').write_text(''); (p / 'factory/place.sh').write_text('1'); (p / '.gitignore').write_text('__pycache__\n')
        (self.t / 'bin/go').write_text('#!/bin/sh\nexit 0\n'); (self.t / 'bin/go').chmod(0o755)
        self.git('init', '-q', '-b', 'main'); self.commit(); self.git('tag', 'v1'); self.git('update-ref', 'refs/remotes/origin/main', 'HEAD')
        (p / 'factory/ask.py').write_text('1'); self.commit()
    def git(self, *a): return subprocess.run(['git', '-C', self.p, '-c', 'user.name=o', '-c', 'user.email=o@o', *a], check=True, capture_output=True, text=True).stdout
    def commit(self): self.git('add', '-A'); self.git('commit', '-qm', 'x')
    def begin(self, *a, **env):
        self.log = self.t / 'log'; self.log.write_text('')
        return subprocess.Popen(['bash', self.p / 'factory/checks/run.sh', *a], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env={**os.environ, 'LOG': str(self.log), 'PATH': f'{self.t}/bin:' + os.environ['PATH'], 'SHAPITO_HOME': str(self.t / 'home'), **env})
    def run_sh(self, *a, **env):
        p = self.begin(*a, **env); r = subprocess.CompletedProcess(a, None, *p.communicate()); r.returncode = p.returncode
        self.ran = [l.split()[0] for l in self.log.read_text().splitlines() if l.endswith('begins')]
        for d in re.findall(r'all output: (/private/tmp/shpt\.\w+)', r.stdout): shutil.rmtree(d)
        return r
    def release(self, name='v2'): return subprocess.run(['bash', self.p / 'tools/release.sh', name, self.t / 'out'], capture_output=True, text=True)
    def refused(self, yes=True, name='v2'):
        r = self.release(name); self.assertNotEqual(r.returncode, 0)  # let through, it soon misses the rest of the repository
        self.assertEqual(('has not passed its checks' in r.stdout, 'archive' in r.stderr or 'pathspec' in r.stderr), (yes, not yes), r.stderr)
    def test_before_a_push_the_heavy_sets_are_only_named(self):
        r = self.run_sh(); wanted = touched.choose(['factory/ask.py'])[0]
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr); self.assertEqual(sorted(self.ran), sorted(x for x in wanted if x not in HEAVY))
        later = re.search(r'^LATER (.*?):', r.stdout, re.M)[1].split(); self.assertEqual(sorted(later), sorted(x for x in wanted if x in HEAVY)); self.refused()
    def test_a_release_runs_all_that_changed_and_the_heavy_ones_singly(self):
        self.git('update-ref', 'refs/remotes/origin/main', 'HEAD')  # already pushed: counted from the last release all the same
        r = self.run_sh('release'); self.assertEqual(r.returncode, 0, r.stdout + r.stderr); self.assertEqual(sorted(self.ran), sorted(touched.choose(['factory/ask.py'])[0]))
        lines = [l.split() for l in self.log.read_text().splitlines()]; first = min(i for i, l in enumerate(lines) if l[0] in HEAVY)
        self.assertFalse([l for l in lines[first:] if l[0] not in HEAVY])
        for begin, end in zip(lines[first::2], lines[first + 1::2]): self.assertEqual((begin[0], begin[1], end[1]), (end[0], 'begins', 'ends'))
        self.refused(False); (self.p / 'factory/ask.py').write_text('2'); self.commit(); self.refused()
    def test_after_a_failure_only_the_rest_runs_again(self):
        r = self.run_sh('release', FAILS='part'); self.assertEqual(r.returncode, 1); self.assertIn('BAD   part', r.stdout); self.refused()
        r = self.run_sh('release'); self.assertEqual((r.returncode, self.ran), (0, ['part'])); self.refused(False)
        self.run_sh('only', 'part', FAILS='part'); self.refused(); self.run_sh('release'); self.assertEqual(self.ran, ['part'])  # it failed after it had passed
    def test_a_set_that_left_no_result_has_not_passed(self):
        (self.p / 'factory/checks/limited.py').write_text('import os; os._exit(0)'); self.commit()
        r = self.run_sh('release'); self.assertEqual(r.returncode, 1); self.assertIn('BAD   part\n', r.stdout); self.refused()
    def test_whoever_stops_the_run_stops_what_was_to_follow(self):
        for mode, first, s in ((('only', 'part', 'part-odd', 'spec'), 1, signal.SIGINT), (('only', 'review', 'talk2', 'part'), 2, signal.SIGTERM)):
            with self.subTest(s):
                p = self.begin(*mode, NAP='3')
                for _ in range(100):
                    if self.log.read_text().count('begins') == first: break
                    time.sleep(.1)
                p.send_signal(s); out = p.communicate(timeout=10)[0]; self.assertEqual(p.returncode, 130); self.assertIn('STOPPED', out); shutil.rmtree(re.search(r'/private/tmp/shpt\.\w+', out)[0])
                time.sleep(3.2); self.assertEqual((self.log.read_text().count('begins'), self.log.read_text().count('ends')), (first, 0))
    def test_a_version_that_changed_meanwhile_is_not_written_down(self):
        r = self.run_sh('release', EDITS=str(self.p / 'factory/ask.py')); self.assertEqual(r.returncode, 1); self.assertIn('NOT WRITTEN DOWN', r.stdout); self.git('checkout', '-q', '.'); self.refused()
    def test_a_version_that_has_its_tag_is_counted_from_the_one_before(self):
        self.git('tag', 'v2'); self.run_sh('release'); self.assertIn('part', self.ran)
    def test_what_is_not_in_a_commit_is_not_written_down(self):
        (self.p / 'factory/ask.py').write_text('3'); self.assertEqual(self.run_sh('release').returncode, 2); self.assertEqual(self.ran, [])
        r = self.run_sh('all'); self.assertIn('NOT WRITTEN DOWN', r.stdout); self.assertEqual(set(HEAVY) - set(self.ran), set()); self.commit(); self.refused()
    def test_the_checks_may_build_a_trial_of_an_unchecked_version(self):
        self.refused(); self.refused(name='0.6.0'); self.refused(False, 'map-fixture')
    def test_a_release_of_words_needs_no_set(self):
        self.git('tag', 'v2'); (self.p / 'README.md').write_text('x'); self.commit(); r = self.run_sh('release')
        self.assertEqual((r.returncode, self.ran), (0, [])); self.refused(False)
    def test_named_sets_run_alone_and_a_wrong_name_is_an_error(self):
        self.assertEqual((self.run_sh('only', 'part', 'door').returncode, sorted(self.ran)), (0, ['door', 'part'])); self.refused()
        r = self.run_sh('only', 'prat'); self.assertEqual(r.returncode, 1); self.assertIn('no such set', r.stdout); self.assertEqual(self.run_sh('only').returncode, 2)
if __name__ == '__main__': unittest.main()
