#!/usr/bin/env python3
"""Requirements: the agents write drafts, this program makes documents of them. It alone calls `shapito`, so no agent can sign or approve anything.
papers.py RUN old          is there a project for the scout to read
papers.py RUN goal | spec | stories | design | tasks  drafts -> documents with passports, checked; what is wrong goes back to the author. Exit 5: sent back
papers.py RUN agreed       the owner said yes to the goal"""
import json, os, re, shutil, subprocess, sys, time, place, tongue
DRAFT, GOAL_WORDS, MOST = 'shapito-draft', 300, 10
CRITERIA = 40
GOAL = ['Problem', 'Outcome', 'Out of scope', 'Assumptions']
def folder(P, run):
    """Never through a link, which may lead out of our copy to the files of this computer, nor inside a project within the project."""
    def free(x): return not (P / x).is_symlink() and not (P / x).is_file() and not any(l.startswith('160000') and l.endswith('\t' + x) for l in subprocess.run(['git', '-C', P, 'ls-files', '-s', '--', x], capture_output=True, text=True).stdout.splitlines())
    for x in (['docs', 'docs/shapito'], ['shapito-docs']):
        if all(free(y) for y in (*x, f'{x[-1]}/{run}')): return f'{x[-1]}/{run}'
    sys.exit('docs and shapito-docs both lead out of the project')
def body(f): return re.sub(r'\A---\n.*?\n---\n', '', f.read_text(), count=1, flags=re.S)
class Papers:
    def __init__(s, run): s.run, s.R = run, place.RUNS / run; s.P = s.R / 'project'
    def git(s, *a): return subprocess.run(['git', '-C', s.P, '-c', 'user.name=factory', '-c', 'user.email=factory@local', '-c', 'core.hooksPath=/dev/null', *a], capture_output=True, text=True, check=True).stdout.strip()
    def tool(s, *a, ok=True):
        p = subprocess.run([place.H / 'bin/shapito', *a], cwd=s.P, capture_output=True, text=True,
                           env={**os.environ, 'SHAPITO_PAPERS': '1'})
        if ok and p.returncode: sys.exit(f'shapito {a[0]}: {p.stderr}{p.stdout}')
        return p
    def log(s, **k):
        with open(s.R / 'journal.jsonl', 'a') as f: f.write(json.dumps({'at': round(time.time(), 2), **k}, ensure_ascii=False) + '\n')
    def docs(s, of=None):
        """name -> (state, id, revision) of this work."""
        out = {}
        for l in s.tool('status').stdout.splitlines():
            state, ref, work, path = l.split(None, 3)
            if work == (of or s.run): i, rev = ref.split('@'); out[path.rsplit('/', 1)[1][:-3]] = (state, i, rev)
        return out
    def ref(s, *kinds): d = s.docs(); return [f'{d[k][1]}@{d[k][2]}' for k in kinds]
    def write(s, kind, text, *of, name=None, work=None):
        work = work or s.run; name = name or kind; f = s.P / folder(s.P, work) / f'{name}.md'; of = [x if '@' in x else s.ref(x)[0] for x in of]
        if name not in s.docs(work): f.parent.mkdir(parents=True, exist_ok=True); s.tool('new', '-kind', kind, '-work', work, '-path', str(f.relative_to(s.P)), *(['-from', ','.join(of)] if of else []), '-as', 'author')
        head = f.read_text()[:-len(body(f)) or None]; new = re.sub(r'(?m)^derived_from:.*$', f"derived_from: [{', '.join(of)}]", head, count=1) + text
        if new != f.read_text(): f.write_text(new); s.tool('revise', s.docs(work)[name][1], '-base', s.docs(work)[name][2], '-as', 'author')
        s.tool('archivist', '-pending', '-work', work)
        p = s.tool('check', s.docs(work)[name][1], ok=False)
        return [f"{name}.md: {l.split(': ', 1)[-1]}" for l in p.stdout.splitlines() if ': ' in l] or [p.stderr] if p.returncode else []
    def stage(s): s.git('add', '-A'); s.git('add', '-f', *[x for x in ('.sdd', DRAFT, *(folder(s.P, w) for w in {s.run, s.run.rsplit('-s', 1)[0]})) if (s.P / x).exists()]); s.git('rm', '-q', '--cached', '--ignore-unmatch', '.sdd/lock')  # the project may ignore them
    def commit(s, what): s.stage(); s.git('commit', '-q', '--allow-empty', '-m', what); return s.git('rev-parse', 'HEAD')
    def drafts(s):
        D = s.P / DRAFT
        if any(x.is_symlink() for x in (s.P / '.sdd', *(s.P / '.sdd').glob('*'), D, *D.glob('*'))):  # it would read or write files of this computer
            s.log(role='check', event='end', outcome='broke', why='.sdd or a draft is a link to another place'); sys.exit(1)
        return D
    def make(s, stage):
        D = s.drafts(); want = ['context', 'goal'] if stage == 'goal' else ['spec']; wrong = []
        if not (s.P / '.sdd/journal.jsonl').exists(): s.tool('init')
        text = {k: (D / f'{k}.md').read_text().strip() + '\n' for k in want if (D / f'{k}.md').is_file()}; have = s.docs()
        wrong += [f'{DRAFT}/{k}.md is missing' for k in want if k not in text and k not in have] + ([] if text else ['no draft was written'])
        wrong += [f'{k}.md: write it without a passport, from the title on' for k, t in text.items() if t.startswith('---')]
        if (n := len(text.get('goal', '').split())) > GOAL_WORDS: wrong.append(f'the goal has {n} words, the owner reads {GOAL_WORDS} at most')
        wrong += [f'the goal has a section of its own: {x}. Only these are read: ' + ', '.join(GOAL) for x in re.findall(r'(?m)^##[ \t]+(.+?)[ \t]*$', text.get('goal', '')) if x not in GOAL]
        if (n := len(re.findall(r'(?m)^### REQ-', text.get('spec', '')))) > MOST: wrong.append(f'{n} requirements, {MOST} at most: keep the first useful slice')
        if (n := len(re.findall(r'(?m)^- AC-', text.get('spec', '')))) > CRITERIA: wrong.append(f'{n} criteria, {CRITERIA} at most: keep the first useful slice and what matters in it')
        if not tongue.english(text.get('context', '')): wrong.append('context.md is for the agents: write it in English, put the words of the owner in quotes')
        if not wrong:
            for k in text: wrong += s.write(k, text[k], *{'context': [], 'goal': ['context'], 'spec': ['goal', 'context']}[k])
            if stage == 'goal' and 'goal' not in text: wrong += s.write('goal', body(s.P / folder(s.P, s.run) / 'goal.md'), 'context')  # it stands on the newest context
        s.close(stage, wrong, stage == 'goal')
    def close(s, stage, wrong, settled):
        """settled: nobody judges it after us."""
        D = s.P / DRAFT
        if not wrong:
            s.tool('archivist', '-work', s.run)
            result = s.tool('archivist', '-verify', '-work', s.run, ok=False)
            if result.returncode:
                wrong = (result.stdout or result.stderr).splitlines()
        if not wrong: shutil.rmtree(D, ignore_errors=True)  # a refused draft stays: the author corrects it, not invents it again
        h = s.commit(stage); why = '\n'.join(wrong)
        if wrong or settled: (s.R / 'verdict').write_text(json.dumps({'verdict': 'reject' if wrong else 'accept', 'version': h})); (s.R / 'notes').write_text('The form of the documents is wrong:\n' + why if wrong else '')
        s.log(role='check', event='end', outcome='check-failed' if wrong else 'done', version=h[:7], **({'why': why} if wrong else {})); print(why or h[:7]); sys.exit(5 if wrong else 0)
    def agreed(s):
        g = s.docs()['goal']  # accepted already: we were cut off in the middle, the rest is done again
        if g[0] != 'accepted' and s.git('rev-parse', 'HEAD') != (s.R / 'approved-version').read_text(): sys.exit('changed after it was shown')
        if g[0] != 'accepted': s.tool('approve', g[1], '-rev', g[2], '-as', 'owner')
        h = s.commit('goal agreed')
        for f in ('verdict', 'notes', 'approved-version'): (s.R / f).unlink(missing_ok=True)
        s.log(role='owner', event='agreed', document=f'{g[1]}@{g[2]}', version=h[:7]); (s.R / 'goal-agreed').touch()
    def title(s):
        t = re.sub(r'^#+\s*', '', body(s.P / folder(s.P, s.run) / 'spec.md').strip().split('\n')[0]).strip()
        return t if re.match('требования', t, re.I) else 'Требования: ' + t
    def signed(s):
        """The owner's yes to the requirements goes into the documents themselves; the version with it."""
        done = subprocess.run(['git', '-C', s.P, 'rev-parse', '-q', '--verify', 'refs/shapito/signed'], capture_output=True, text=True).stdout.strip()
        if done and s.git('rev-parse', done + '~1') == s.git('rev-parse', 'HEAD'): return done
        d = s.docs()['spec']; s.tool('approve', d[1], '-rev', d[2], '-as', 'owner'); s.tool('ready', s.run); s.stage()
        h = s.git('commit-tree', s.git('write-tree'), '-p', 'HEAD', '-m', 'requirements agreed'); s.git('update-ref', 'refs/shapito/signed', h); return h  # what was judged stays the last version here, so a delivery that was cut off can be repeated
def old(run):
    """A project with nothing but papers and settings has nothing to scout."""
    B = os.environ.get('BASE', '')
    if not B.startswith('/'): return True
    files = subprocess.run(['git', '-C', B, 'ls-tree', '-r', '--name-only', '-z', 'HEAD'], capture_output=True, text=True, check=True).stdout.split('\0')
    return any(f and not re.search(r'(^|/)\.|^(readme|license|licence|changelog)[^/]*$|\.(md|txt)$', f, re.I) for f in files)
if __name__ == '__main__':
    run, what = sys.argv[1:3]
    if what == 'old': sys.exit(not old(run))
    if what == 'agreed': Papers(run).agreed()
    elif what in ('stories', 'design', 'tasks'): import plan; plan.Plan(run).make(what)
    else: Papers(run).make(what)
