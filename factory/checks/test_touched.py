"""The choice of checks: every file is known, every set exists and is asked for by something, a stranger asks for all."""
import pathlib, re, subprocess, sys, tempfile
C = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(C)); import touched
run = (C / 'run.sh').read_text()
there = set(re.findall(r'\bone ([a-z][a-z0-9-]*) ', run)) | {'talk-' + x for x in ('Rules', 'Conversation', 'BadAnswers', 'Check')}
asked = {x for f in touched.T['files'] for x in touched.sets(f)} - {'all'}
assert asked == there, f'only in the table: {asked - there}; nobody asks for: {there - asked}'
assert (heavy := set(touched.T['heavy'])) <= there, f'no such heavy set: {heavy - there}'
known = [*touched.T['files'], *touched.T['unchecked'], *touched.T['words']]
assert len(known) == len(set(known)), 'a file stands in two places'
files = subprocess.run(['git', '-C', touched.TOP, 'ls-files', '--cached', '--others', '--exclude-standard', '-z'], capture_output=True, text=True, check=True).stdout.split('\0')[:-1]
assert not (lost := [f for f in files if touched.sets(f) is None]), f'add to touched.json: {lost}'
for x in known: assert x == '.beads/' or any(f.startswith(x) for f in files), f'no such file any more: {x}'  # the task tracker lives only in the owner's folder
assert touched.choose(['factory/new.py', 'README.md'])[0] == ['all']  # a stranger
assert touched.choose(['README.md']) == ([], ['README.md: nothing to run'])
assert touched.sets('.beads/issues.jsonl') == []
assert touched.choose(['factory/checks/test_review.py'])[0] == ['choice', 'review']  # a scenario may name a file the table does not send to it
assert touched.choose(['factory/setup.sh']) == ([], ['factory/setup.sh: NO SET CHECKS IT'])  # said aloud, not passed over
assert touched.sets('shapito/help.go') == ['go'] and 'spec' in touched.sets('shapito/main.go')  # the longest beginning wins
# a set added to run.sh or changed there runs alone, what all sets stand on asks for all
L = touched.listed; assert L(run, run) == ['choice'] and L(run, run.replace('one rules ', 'one fresh true; one rules ')) == ['choice', 'fresh']
assert L(run, run.replace('test_rules.py"', 'test_rules.py" x')) == ['choice', 'rules'] and L(run, re.sub(r'one rules [^;]*; ', '', run)) == ['choice']  # taken away: the table must follow
assert L('one a x; one a y;', 'one a y;') == L('one a x; one a y;', 'one a z; one a y;') == ['choice', 'a']  # listed twice
assert L('one a x; wait; one b y; one c z;', 'one a x; one b y; wait; one c z;') == ['choice', 'b']  # moved
assert L('# x\nexport A;\none a x;', '# x export A;\none a x;') is None and L('w\none a x;', 'w\none b y;\none a x;') == ['choice', 'b']  # lines count
assert L(run, run.replace('export QUIET=1', 'export QUIET=2')) is None and L(run, run.replace('$m "$@"', '$m "$@" x')) is None
assert touched.choose([touched.RUN, 'README.md'], ['fresh'])[0] == ['choice', 'fresh'] and touched.choose([touched.RUN])[0] == ['all']
# a scenario that names a file of the factory must be asked for by that file, by one of the sets it is cut into
scripts = {n: re.findall(r'\$C/([a-z_]+\.(?:sh|py))', l)[0] for n, l in re.findall(r'\bone ([a-z][a-z0-9-]*) ([^;]*\$C/[^;]*)', run)}
for n, script in scripts.items():
    if n in ('choice', 'runner'): continue  # they name files as examples
    text = (C / script).read_text() + ''.join((C / x).read_text() for x in re.findall(r'\$C/(scen\.sh)', (C / script).read_text()))
    for f in files:
        if f.startswith('factory/') and '/checks/' not in f and f.count('/') < 3 and not f.endswith('.md') and '/dags/round' not in f and re.search(r'(?<![\w-])' + re.escape(pathlib.Path(f).name if 'dags/' not in f else pathlib.Path(f).stem) + r'(?![\w.-])', text):
            s = touched.sets(f); assert {'all', *(x for x in scripts if scripts[x] == script)} & {*s}, f'{script} names {f}, which does not ask for {n}'
with tempfile.TemporaryDirectory() as t:  # what is committed, changed, new, moved and deleted counts, what main did meanwhile does not
    git = lambda *a: subprocess.run(['git', '-C', t, '-c', 'user.name=o', '-c', 'user.email=o@o', *a], check=True, capture_output=True)
    p = pathlib.Path(t); w = lambda *n: [(p / x).write_text(x * 30) for x in n]
    git('init', '-q', '-b', 'main'); w('kept', 'edited', 'moved', 'gone'); git('add', '-A'); git('commit', '-qm', '1'); git('switch', '-qc', 'work')
    w('committed'); git('mv', 'moved', 'новый'); git('add', '-A'); git('commit', '-qm', '2'); w('new'); (p / 'edited').write_text('x'); (p / 'gone').unlink()
    git('stash', '-u'); git('switch', '-q', 'main'); w('others'); git('add', '-A'); git('commit', '-qm', '3'); git('switch', '-q', 'work'); git('stash', 'pop')
    touched.TOP = p; assert touched.changed('main') == ['committed', 'edited', 'gone', 'moved', 'new', 'новый'], touched.changed('main')
print('ok')
