#!/usr/bin/env python3
"""One step of the factory: role -> kit -> sandbox -> adapter -> journal.
step.py RUN ROLE TASK [--plan FILE] ; prints one JSON line. Exit: 0 done, 2 refused before start, 3 broke, 4 result refused, 5 check failed, 6 a question to the owner, 7 a changed file is not named: the work is kept, ask the same role again."""
import hashlib, json, os, re, subprocess, sys, tempfile, shutil, time, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent)); import effort, instruments, journal_read as trace, limits, papers, prompt as passports, registry, review, rules, timing, tongue, order as door, place
F, MSB = place.F, place.MSB
run, role, task = sys.argv[1:4]; plan = sys.argv[5] if '--plan' in sys.argv else None
R = place.RUNS / run; R.mkdir(parents=True, exist_ok=True); proj = R / 'project'
def log(kind, **k):
    with open(R / 'journal.jsonl', 'a') as f: f.write(json.dumps({'at': round(time.time(), 2), 'role': role, 'event': kind, **k}, ensure_ascii=False) + '\n'); f.flush(); os.fsync(f.fileno())
def end(code, outcome, **k):
    if code == 4 and outcome != 'old-tests' and r.get('reads_notes'): judge('reject', k['why'])  # the author gets the reason
    if code == 4 and outcome != 'old-tests' and role.startswith('tester'): (R / f'refused-{role}.md').write_text(k['why'])  # not notes and verdict: those speak to the coder
    log('end', outcome=outcome, **k); print(json.dumps({'outcome': outcome, **k}, ensure_ascii=False)); sys.exit(code)
def question(q):
    s = R / 'owner-said.md'; (R / 'question.md').write_text(q + ('\n\nThe owner has already seen an earlier version, sent it back and said this. The new order must say it too:\n' + s.read_text() if s.exists() and O.get('path') not in ('story', 'task') else ''))
def judge(v, notes): (R / 'verdict').write_text(json.dumps({'verdict': v, 'version': git('rev-parse', 'HEAD').stdout.strip()})); (R / 'notes').write_text(notes)
def spoken_of(f, told, paths):
    """Whether the notes speak of this file: by its path, or by an end of the path that no other file of `paths` has."""
    parts = f.split('/'); told = re.sub(r'(?<![\w./-])(/work/|\./)', '', told)  # as the agent sees the project
    for i in range(len(parts)):
        short = '/'.join(parts[i:])
        if i and sum(p == short or p.endswith('/' + short) for p in paths) != 1: continue
        if re.search(r'(?<![\w./-])' + re.escape(short) + r'(?![\w-]|\.\w)', told): return True
    return False
def diff_of(patch, files):
    """What the kept patch does to these files, for a role that did not keep its memory."""
    with tempfile.TemporaryDirectory() as d:
        index = {**os.environ, 'GIT_INDEX_FILE': d + '/index'}
        git('read-tree', 'HEAD', env=index, check=True); git('apply', '--cached', patch, env=index, check=True)
        each = max(20000 // len(files), 1000); shown = []
        for f in files:  # a file may be in any encoding, and one long file must not hide the others
            got = subprocess.run(['git', '-C', str(proj), 'diff', '--cached', '--no-renames', '--no-ext-diff', '--no-textconv', 'HEAD', '--', f], env=index, capture_output=True, check=True).stdout.decode(errors='replace')
            shown.append(got if len(got) <= each else got[:each] + f'\n[the rest of {f} is cut off]\n')
        return ''.join(shown)
def missing(rc, tail): return rc == 127 and re.search(r": [^/\s:]+: (?:command )?not found|env: .?[^/\s:]+: No such file", tail)  # a program that is not there, not a script of the project that is yet to be written
def git(*a, **k): return subprocess.run(['git', '-C', str(proj), '-c', 'user.name=factory', '-c', 'user.email=factory@local', '-c', 'core.hooksPath=/dev/null', *a], capture_output=True, text=True, **k)
BASE = os.environ.get('BASE', 'project')
if not proj.exists():  # a project of the owner is taken as its last commit; what is not committed stays with the owner
    if BASE.startswith('/'): subprocess.run(['git', 'clone', '-q', '--no-hardlinks', BASE, proj], check=True, capture_output=True); git('remote', 'remove', 'origin')
    else: shutil.copytree(F / 'checks/projects' / BASE, proj); git('init', '-q'); git('add', '-A'); git('commit', '-qm', 'start')
    (R / 'base').write_text(git('rev-parse', 'HEAD').stdout.strip())
O = json.loads((R / 'order.json').read_text())['order'] if (R / 'order.json').exists() else {}; check = (R / 'check').read_text() if (R / 'check').exists() else O.get('check') or place.PY  # a part of a bigger work learns its check when it is planned
at = lambda c: check if c == '@check' else c
# Roles: build the kit or refuse
role_path = place.find('roles', f'{role}.json')
sources = passports.Sources()
try:
    raw_role = role_path.read_bytes()
    r = json.loads(raw_role)
except (OSError, ValueError, passports.BadPrompt) as e:
    end(2, 'refused', why=str(e))
T = json.load(open(F / 'tools.json'))
code_review = role in review.ROLES
try: required = review.expected(R) if code_review else None
except (OSError, ValueError, KeyError, IndexError, TypeError) as e: end(2, 'refused', why=f'criterion scope: {e}')
agreed = task  # the owner said yes to these words, what is added below is not a part of them
completed, repairs = 0, 0
if code_review or role == 'coder':
    review_lock = review.lock(R)
    completed, repairs = review.counts(R)
    if role == 'coder' and review.pending(R):
        print(json.dumps({'outcome': 'done', 'why': 'the last work still waits for its check or review'})); sys.exit()  # they broke, not the work
    if completed >= review.caps(R)[0] or role == 'coder' and review.exhausted(R):
        end(0, 'review-limit', why='the code review budget is exhausted')
    if code_review and review.stuck(R):
        end(2, 'refused', why='the reviewer broke several times in a row, the owner has to say whether to try again')
    previous = review.history(R)
    if code_review and previous:
        pending = review.describe(review.blockers(previous[-1]))
        task += '\n\nPrevious review blockers (keep their IDs on this task):\n' + (pending or 'None.')
        if again := review.unclear(previous[-1]):
            task += '\n\nThe previous review could not find out whether these defects scored below 5 are old. Check them again and report those that remain under the same IDs:\n' + review.describe(again)
        deferred = review.deferred(previous)
        if deferred:
            known = '\n'.join(f"{finding['id']}: {finding['title']}" for _, finding in deferred.values())
            task += '\n\nIDs already assigned to deferred findings. Use a new ID for a new finding:\n' + known
    # The base of a task holds the tasks before it, so what one of them broke looks old there. The whole part has its own base.
    parts = []
    for path in sorted(place.RUNS.glob(f'{run}-t*/reviews.jsonl')) if code_review and not previous else []:
        past = review.history(path.parent)
        parts += [f for f in review.spared(past) if not f.get('late')] + (review.blockers(past[-1]) if (path.parent / 'review-limit').exists() else [])
    if parts:
        task += '\n\nReviews of single tasks left these defects scored below 5 open. Check each one again against /job/base, the version before this whole part, and report those that remain, with new IDs and the origin you see there:\n' + review.describe(parts)
try: debt, agreed_on = (registry.closed(registry.load(proj), run), registry.agreed(proj, run)) if code_review else ([], '')
except registry.Broken as e: end(2, 'refused', why=str(e))
if code_review:
    task += '\n\nFor a confirmed cause use identity: invariant_id naming the shared approved invariant/check (including TC IDs), criterion_id for this specific finding, stable component, cause_id and case_id, and evidence explaining why the same causal invariant failed. Reuse known cause IDs only with concrete matching evidence; distinguish a new reproduction from the same case reworded. If ambiguous return identity null, never merge by title or root alone. Known causes and cases from this run:\n' + (review.identities_told(previous) or 'None.')
if required is not None: task += '\n\nFactory-approved criterion IDs: ' + (', '.join(required) or '(none)') + '. Return exactly one criterion record for each of these IDs and no others. Advances and not-yet-due keeps are not judged. Accept only if every listed criterion is met; if a required check is blocked, mark unchecked and return undecided unless a blocking defect already requires reject.'
if debt: task += '\n\nAlready in the debt registry. Do not report these again. Only with new evidence, a changed contract or a higher severity: then set reopens to the number and say what is new.\n' + registry.told(debt)
other_design = review.redesign(R) if role == 'coder' else ''
if other_design: task += '\n\n' + other_design
if role == 'coder':
    try: again = registry.repeated(registry.load(proj))
    except (registry.Broken, SystemExit) as e: end(2, 'refused', why=str(e))
    if again: task += '\n\nThese causes keep coming back in this project. Where your work touches one, close the whole class, do not add one more case:\n' + again
if r['program'] != 'command':
    try:
        r = json.loads(sources.bound(role_path))
    except (ValueError, passports.BadPrompt) as e:
        end(2, 'refused', why=str(e))
try: r['model'], depth = effort.pick(effort.of(R), role, r)
except ValueError as e: end(2, 'refused', why=str(e))
if depth in effort.DEEP: r['minutes'] *= 2  # the time of a role is measured on the usual depth
nobody = sorted(set(r) - set(rules.RESTRICTIONS) - rules.FREE)
if nobody and r['program'] != 'command': log('end', outcome='refused'); print(json.dumps({'outcome': 'refused', 'why': f'nobody holds these restrictions of the role: {nobody}'})); sys.exit(2)
try: I = instruments.of(role, O.get('path'), R / 'strategy.json' if os.environ.get('SHPT_CHECKS') == '1' and (R / 'strategy.json').exists() else None, read_source=sources.bound) if r['program'] != 'command' else {}
except (instruments.Bad, passports.BadPrompt) as e: end(2, 'refused', why=str(e))
if set(I) & set(r.get('stages', {})): end(2, 'refused', why=f"an instrument has the name of a stage: {sorted(set(I) & set(r['stages']))}")
if I: r['stages'] = {**I, **r.get('stages', {})}; r['tools'] = [*r['tools'], 'stage']  # an instrument is a stage: no receipt, no work
kept = R / f'unnamed-{role}.json'
behind = [R / n for n in ('owner-said.md', f'refused-{role}.md', *(f'notes-{who}.md' for who in r.get('reads_from', [])))]
asked_for = hashlib.sha256('\0'.join([task, *(f.read_text() if f.exists() else '' for f in behind)]).encode()).hexdigest()  # new words to the role: kept work does not answer them
unnamed = json.loads(kept.read_text()) if kept.exists() else None
if unnamed and (unnamed['version'] != git('rev-parse', 'HEAD').stdout.strip() or unnamed['task'] != asked_for or unnamed['asked'] >= 2): kept.unlink(); unnamed = None  # the project or the task moved on, or asking did not help: the work is done anew
if unnamed:  # the work is kept, only the words are missing
    I = {}; r.update(stages={}, must_call=[], tools=['read', 'write'], asks=False, minutes=min(r['minutes'], 5), here='Your work is finished and kept outside. /work holds the version before your work: your changes are in the task. Change nothing there, it is thrown away. Write only /notes/tests.md.')
bad = [t for t in r['tools'] if t not in T] + [t for t in r['must_call'] if t not in r['tools']]
texts = []
if r['program'] != 'command':
    try:
        if not r['instruction']:
            raise passports.BadPrompt(f'{role}: no registered prompt configured')
        paths = [F.parent / r['instruction'], *(place.find('practices', f'{name}.md') for name in r['practices'])]
        texts = [sources.read(path).strip() for path in paths]
        for name in ('tongue.py', 'instruments.py'):
            sources.bound(F / name)
    except passports.BadPrompt as e:
        end(2, 'refused', why=str(e))
if bad: end(2, 'refused', why=f'unknown or ungranted: {bad}')
if not plan and r['program'] != 'command': door.need(run, task=agreed)  # real models work only for an order the owner agreed to
if role in ('check-first', 'check', 'check-alone'):
    project_paths = ('--', '.', ':!.sdd/lock')
    if git('status', '--porcelain', '--untracked-files=all', *project_paths, check=True).stdout:
        end(2, 'refused', why='the factory checkout has uncommitted changes before passport reconciliation')
    result = place.archive_passports(proj)
    if result.returncode:
        end(2, 'refused', why=result.stderr or result.stdout)
    if result.stdout:
        log('passports', text=result.stdout)
    if git('status', '--porcelain', '--untracked-files=all', *project_paths, check=True).stdout:
        git('add', '-A', check=True); git('add', '-f', '.sdd', check=True)  # the project may ignore them; around an ignored path git refuses to add
        git('reset', '-q', '--', '.sdd/lock', check=True)
        git('commit', '-qm', 'Reconcile document passports', check=True)
    if role != 'check-first':
        for scope in place.passport_scopes(run, O.get('path')):
            result = place.archive_passports(proj, '-verify', '-work', scope)
            if result.returncode:
                why = (result.stdout or result.stderr).strip()
                judge('reject', why)
                end(5, 'check-failed', why=why)
if not r.get('asks', True): task = task.replace(door.ASK, '')
if (R / 'owner-said.md').exists(): task += '\n\nThe owner has seen the work, sent it back and said this. It is a part of the task and stands above what was said before:\n' + (R / 'owner-said.md').read_text()
if role in ('author-design', 'acceptor-design', 'author-tasks') and O.get('path') == 'story':
    work = run.rsplit('-s', 1)[0]
    signed = place.RUNS / (work + '-s1') / 'stories-agreed'
    story_file = proj / papers.folder(proj, work) / 'stories.md'
    if signed.is_file() and story_file.is_file() and signed.read_text() == git('hash-object', str(story_file), check=True).stdout.strip():
        task += '\n\nThe owner has approved the exact overall decomposition shown in stories.md. The explicit story-plan gate is completed. Earlier directions to wait for that approval are satisfied; proceed only with the current design or tasks, not implementation.'
if r.get('reads_notes') and (R / 'notes').exists(): task += '\n\nThe work was returned:\n' + (R / 'notes').read_text()
for who in r.get('reads_from', []):
    if (R / f'notes-{who}.md').exists(): task += f'\n\n# Notes of the {who}\n\n' + (R / f'notes-{who}.md').read_text()
if '@PAPERS@' in (r['here'] or ''):
    try: r['here'] = r['here'].replace('@PAPERS@', f'/work/{papers.folder(proj, run)}')
    except SystemExit as e: end(2, 'refused', why=str(e))
if '@SPEC@' in (r['here'] or ''): r['here'] = r['here'].replace('@SPEC@', f"/work/{papers.folder(proj, run.rsplit('-s', 1)[0])}")
if (R / f'refused-{role}.md').exists(): task += '\n\nYour last work was refused and thrown away:\n' + (R / f'refused-{role}.md').read_text()
if unnamed: task = 'The work was not taken yet for one reason: these files were changed or deleted and your notes do not name them. In /notes/tests.md name each one by its whole path and say why.\n\n' + '\n'.join('- ' + f for f in unnamed['silent']) + '\n\nWhat the kept work does to them:\n```diff\n' + diff_of(unnamed['patch'], unnamed['silent']) + '```'
prompt = '\n\n'.join(texts + (['# Here\n\n' + r['here'].replace('@CHECK@', '`' + check + '`')] if r['here'] else []) + ([instruments.told(I)] if I else []) + [tongue.told(r.get('for_owner'))])
native = [n for t in r['tools'] for n in T[t][r['program']]]
# Sandbox
host = {'claude': 'api.anthropic.com', 'codex': 'chatgpt.com'}.get(r['program'])
name = f'shpt-{run}-{role}-{os.getpid()}'; job = pathlib.Path('/private/tmp') / name; job.mkdir(mode=0o700); out = job / 'out'; out.mkdir(); j = job / 'job'; j.mkdir()
r['minutes'], stage_sec = timing.limits(place.RUNS, run, role, r)
shutil.copytree(F / 'guest', j / 'guest'); [shutil.copytree(i['folder'], j / 'instruments' / n) for n, i in I.items()]; shutil.copytree(proj, j / 'src', ignore=shutil.ignore_patterns('.git'), symlinks=True)  # a link stays a link: what it points to on this computer must not get in
if r.get('judges'): (j / 'change.diff').write_bytes(subprocess.run(['git', '-C', proj, 'diff', '--text', '--no-color', '--no-renames', '--src-prefix=a/', '--dst-prefix=b/', '--no-ext-diff', '--no-textconv', (R / 'base').read_text(), 'HEAD'], capture_output=True, check=True).stdout)
if code_review:  # the version before the change, to see what was wrong already
    (j / 'base').mkdir(); index = {**os.environ, 'GIT_INDEX_FILE': str(job / 'base-index')}
    git('read-tree', (R / 'base').read_text().strip(), env=index, check=True); git('checkout-index', '-a', '-f', f"--prefix={j / 'base'}/", env=index, check=True)
json.dump({'stage_sec': stage_sec, 'fake': bool(plan) and r['program'] != 'command', 'program': r['program'], 'model': r['model'], 'depth': depth, 'native': native, 'prompt': prompt, 'prompt_passports': sources.refs, 'task': task, 'command': at(r.get('command')), 'stages': {k: at(v['run']) for k, v in r.get('stages', {}).items()}, 'judges': bool(r.get('judges')), 'code_review': code_review, 'delivers': [d for d in r['delivers'] if d and d[0] != '@']}, open(j / 'job.json', 'w'))
if plan and r['program'] != 'command':
    # Only scripted models may use the explicit expected-scope fixture placeholder.
    # Keep literal fixture answers unchanged, including intentionally invalid answers.
    contents = pathlib.Path(plan).read_text()
    if '@CRITERIA@' not in contents:
        shutil.copy(plan, j / 'plan.json')
    else:
        fixture = json.loads(contents)
        for action in fixture:
            said = action.get('say')
            if not isinstance(said, str): continue
            try: answer = json.loads(said)
            except ValueError: continue
            if isinstance(answer, dict) and answer.get('criteria') == '@CRITERIA@':
                answer['criteria'] = [dict(id=c, status='met', evidence='The scripted fixture ran.') for c in required or []]
                action['say'] = json.dumps(answer)
        (j / 'plan.json').write_text(json.dumps(fixture))
CL = place.H / 'claude-limits.json'
if host and not plan:  # do not start what the subscription will cut in the middle. Codex is asked, Claude said it in its last run
    try: lim = limits.codex(str(place.CODEX)) if r['program'] == 'codex' else json.loads(CL.read_text())
    except Exception as e: lim = None; log('limits', program=r['program'], unknown=str(e)[:200])
    if lim: log('limits', program=r['program'], windows=lim)
    full = [w for w in lim or [] if w['used'] >= 95 and w['resets_at'] > time.time()]
    if full: shutil.rmtree(job); end(2, 'refused', why=f"the {r['program']} limit is almost used up, it returns at " + time.strftime('%d.%m %H:%M', time.localtime(max(w['resets_at'] for w in full))))
if host and not plan and r['program'] == 'codex':  # the real key stays outside: the guest gets a placeholder
    a, os.environ['CODEX_TOKEN'] = place.codex_login(); json.dump(a, open(j / 'auth.json', 'w'))
if host and not plan and r['program'] == 'claude' and 'CLAUDE_CODE_OAUTH_TOKEN' not in os.environ:
    os.environ['CLAUDE_CODE_OAUTH_TOKEN'] = place.claude_token()
secrets = [os.environ[k] for k in ('CLAUDE_CODE_OAUTH_TOKEN', 'CODEX_TOKEN', 'SHPT_TEST_SECRET') if os.environ.get(k)]
for d in sorted(R.glob(f'[0-9]*-{role}')):  # a run whose factory died: say what it managed to do, once
    if trace.state(d) == 'lost' and not (d / 'reported').exists():
        t = trace.read(d); log('lost', run=d.name, calls=[c['tool'] for c in t['calls']], **t['spent']); (d / 'reported').touch()
        old = json.load(open(d / 'run.json'))['containers']['agent']; shutil.rmtree(pathlib.Path('/private/tmp') / old, ignore_errors=True)
        subprocess.run([MSB, 'rm', '-f', old], capture_output=True, env={**os.environ, **place.MSB_ENV})
t0 = time.time(); keep = R / f'{int(t0*1000)}-{role}'
log('start', run=keep.name, cause=trace.cause(review.journal_of(R), role), **({'factory': v} if (v := place.version()) else {}), program=r['program'], model=r['model'], **({'depth': depth} if depth else {}), minutes=r['minutes'], granted=native,
    **({'prompts': sources.refs} if sources.refs else {}),
    **({'repair': repairs + 1} if role == 'coder' and completed else {}))
if other_design: log('redesign', cause=review.one_cause(R), after=len(review.history(R)))  # asked for; tried once a review has seen it
menv = {**os.environ, **place.MSB_ENV}
net = ['--no-net'] if (plan and not os.environ.get('SHPT_PROBE_NET')) or not host else ['--tls-intercept', '--net-default-egress', 'deny', '--net-rule', f'allow@{host}:tcp:443', '--secret', {'claude': 'CLAUDE_CODE_OAUTH_TOKEN', 'codex': 'CODEX_TOKEN'}[r['program']] + '@' + host]
argv = [str(MSB), 'run', '-q', '--stream', '-n', name, '-u', '0', '-m', '2G', '--max-duration', f"{int(r['minutes']*60)}s", *net, '--copy-dir', f'{j}:/job', '--mount-dir', f'{out}:/out', *place.sandbox(), '--', 'python3', '/job/guest/entry.py']
order = {'dir': str(keep), 'deadline_sec': int(r['minutes'] * 60), 'secrets': secrets, 'argv': argv, 'brief': f'{prompt}\n\n# Task\n\n{task}', 'info': {'role': role, 'role_digest': hashlib.sha256(prompt.encode()).hexdigest(), 'agent': r['program'], 'model': r['model'] or '', 'start_commit': git('rev-parse', 'HEAD').stdout.strip(), 'containers': {'agent': name}}}
p = subprocess.run([place.RECORDER], input=json.dumps(order), capture_output=True, text=True, env=menv)
sec = round(time.time() - t0, 1); subprocess.run([MSB, 'rm', '-f', name], capture_output=True, env=menv)
if p.returncode == 90: shutil.rmtree(job); end(3, 'broke', sec=sec, why=p.stderr[-300:])
if p.returncode == 91: shutil.rmtree(job); end(3, 'broke', sec=sec, why=p.stderr[-300:])
t = trace.read(keep); calls, spent, text = t['calls'], t['spent'], t['text']
if t['limits']: CL.write_text(json.dumps(t['limits'])); log('limits', program='claude', windows=t['limits'])
files = {f.name: f.read_bytes() for f in out.iterdir() if f.is_file() and not f.is_symlink()}; shutil.rmtree(job)
if any(x.encode() in b for x in secrets for b in files.values()): end(4, 'refused-result', sec=sec, **spent, why='the work contains a secret of the factory')
(keep / 'out').mkdir(); [(keep / 'out' / n).write_bytes(b) for n, b in files.items()]; keep = keep / 'out'
for l in files.get('timeouts.jsonl', b'').decode(errors='replace').split('\n'):  # logged whatever becomes of the role: the next limit grows
    if l.startswith('{'): x = json.loads(l); log('stage-timeout', stage=x['stage'], sec=x['sec'])
if not (keep / 'end.json').exists() and r.get('plans') and sec >= r['minutes'] * 60:  # it would hang again: the analyst must write another
    why = f"`{check}` did not end in {r['minutes']} minutes. Write a command that ends by itself."; judge('reject', why); end(5, 'check-failed', why=why, sec=sec)
if not (keep / 'end.json').exists() and role in ('check', 'check-alone') and sec >= r['minutes'] * 60:  # the same work would hang again
    why = f"`{check}` did not end in {r['minutes']} minutes."; judge('reject', why); end(5, 'check-failed', version=git('rev-parse', '--short', 'HEAD').stdout.strip(), why=why, sec=sec)
if not (keep / 'end.json').exists(): end(3, 'broke', sec=sec, **spent, why=f"the {r['minutes']} minutes were not enough" if sec >= r['minutes'] * 60 else 'the sandbox stopped before the agent finished')
E_ = json.load(open(keep / 'end.json')); info = dict(sec=sec, **spent, text=text)
head = git('rev-parse', 'HEAD').stdout.strip()
if r['program'] == 'command':
    tail = '\n'.join(e['line'] for e in trace.events(keep.parent) if e['event'] == 'output'); tail = re.sub(r'\x1b\][^\x07\x1b]*(\x07|\x1b\\)|\x1b\[[0-9;?]*[ -/]*[@-~]|[^\n\t -~\xa0-\U0010ffff]', '', tail)[-1500:]
    if r.get('plans'):  # the command the analyst wrote is tried before anybody builds on it
        red = (R / 'red').read_text()
        if E_['rc'] and (not red or missing(E_['rc'], tail)): why = f'`{check}` exits {E_["rc"]} on the project as it is now. Write a command that works, or say in red why it must fail before the first task.\n{tail}'; judge('reject', why); end(5, 'check-failed', why=why[:600], sec=sec)
        end(0, 'done', version=head[:7], sec=sec)
    if r.get('first') and E_['rc'] and (not O.get('red') or missing(E_['rc'], tail)) and not (E_['rc'] == 5 and not O):  # before any agent: the order goes back to those who wrote it
        question(f'The check of the project does not pass before any work is done.\nCommand: {check}\nExit code: {E_["rc"]}\n{tail}'); end(6, 'asks', why=tail[-600:], sec=sec)
    if r.get('first'): end(0, 'done', version=head[:7], sec=sec)
    if E_['rc']: judge('reject', f"`{check}` exit {E_['rc']}\n{tail}"); end(5, 'check-failed', version=head[:7], why=tail[-300:], sec=sec)
    if r.get('passes_alone'): judge('accept', 'the check passed')  # paths without an acceptor: the owner decides
    end(0, 'done', version=head[:7], sec=sec, **({'checked_version': head, 'check_command': check} if role == 'check-alone' else {}))
if E_['rc']: end(3, 'broke', why=f"agent exit {E_['rc']}", **info)
if (keep / 'question.md').exists() and not r.get('judges') and r.get('asks', True):  # it does not guess: the owner answers, the work of this step is dropped
    q = (keep / 'question.md').read_text().strip(); question(q); end(6, 'asks', why=q, **info)
if (keep / 'question.md').exists() and not r.get('asks', True): log('unasked', text=(keep / 'question.md').read_text().strip())  # this role assumes; what it wanted to know is still written down
did = {c['tool'] for c in calls}
miss = [t for t in r['must_call'] if not did & set(T[t][r['program']])]
if miss: end(4, 'refused-result', why=f'never called: {miss}', **info)
# Receipts: the agent names the number it was given, the journal of the stage says the same, and nothing changed since
L = [json.loads(l) for l in open(keep / 'receipts.jsonl')] if (keep / 'receipts.jsonl').exists() else []
for l in L: log('receipt', **l)
J = {}
if r.get('judges'):  # the form is held by the program of the agent, the meaning is checked here
    try: J = t['form'] or json.loads(text)
    except ValueError: J = {}
    if not isinstance(J, dict) or J.get('verdict') not in ('accept', 'reject', 'undecided'): end(3, 'broke', why='no clear verdict', **info)
    if role == 'acceptor-stories':
        from plan import story_review_error
        if error := story_review_error(J): end(3, 'broke', why=error, **info)
    if code_review and (error := review.validate(J, ([] if (R / 'owner-said.md').exists() else review.history(R), debt, agreed_on, () if (R / 'owner-said.md').exists() else registry.covered(proj, run)), required=required, identities=required is not None and json.loads((R / 'order.json').read_text()).get('review_scope_version') == 1)):
        end(3, 'broke', why=error, **info)
    report = J.get('report', '')
    if code_review:
        criteria = '\n'.join(f"{row['id']} {row['status']}: {row['evidence']}" for row in J['criteria'])
        report = '\n\n'.join(filter(None, (criteria, review.describe(J['findings']))))
    text = f"{report}\nreceipt {J.get('receipt', '')}"; info['text'] = report; info['owner'] = '\n'.join(filter(None, (code_review and review.marks(J), str(J.get('owner') or ''))))
if unnamed:  # only the words of this run count: the files are those of the run that did the work
    E_.update(files=unnamed['files'], deleted=unnamed['deleted']); shutil.copy(unnamed['patch'], keep / 'patch')
    (keep / 'notes.md').write_text(unnamed['notes'] + '\n\n' + ((keep / 'notes.md').read_text() if (keep / 'notes.md').exists() else ''))
def theirs(f): return os.path.lexists(proj / f) and (not git('cat-file', '-e', f"{(R / 'base').read_text()}:{f}").returncode or set(git('log', '--format=%s', (R / 'base').read_text() + '..HEAD', '--', f).stdout.split('\n')[:-1]) != {role.split('-')[0]})  # somebody else wrote it or changed it
old = (keep / 'old-tests.md').read_text() if (keep / 'old-tests.md').exists() and r.get('must_not_touch') else ''
old = old if any(pathlib.Path(f).name in old for d in r.get('must_not_touch', []) for f in git('-c', 'core.quotepath=false', 'ls-files').stdout.split('\n') if f and place.hits(f, d) and theirs(f)) else ''  # it must name a test that was there
for st, v in r.get('stages', {}).items():
    mine = [l for l in L if l['stage'] == st]
    named = [l for l in mine if (l['receipt'] == J['receipt'] if code_review and st == 'tests' else l['receipt'] in text)]
    last = named[-1] if named else {}
    why = 'was never run' if not mine else 'was run, but its receipt is not in the report' if not named else ''
    if not why and last['tree'] != E_['base' if J else 'tree']: why = 'was run on other files than the ones handed over'
    if not why and (code_review and st == 'tests' or J.get('verdict', 'accept') == 'accept') and v['must'] != 'any' and (last['rc'] == 0) != (v['must'] == 'pass') and not (old and st not in I): why = f"ended with {last['rc']}, but it must {v['must']}"
    if why: end(3 if J else 4, 'broke' if J else 'refused-result', why=f'stage {st} {why}', **info)
if r.get('judges') or r.get('throwaway'): E_['files'] = []  # their copy is thrown away: whatever they did to it, nothing leaves it
LOCKED = ['.sdd/'] + (['docs/shapito/', 'shapito-docs/'] if O.get('path') in ('task', 'story') else [])  # what the owner agreed to is changed by papers.py alone
alien = [f for f in E_['files'] if any(f.startswith(d) for d in LOCKED) or not any(place.hits(f, d) for d in r['delivers']) or (any(place.hits(f, d) for d in r.get('must_not_touch', [])) and theirs(f))]
if alien: end(4, 'refused-result', why=f'files outside the role: {alien}', **info)
if old and last['rc']:  # the author says an old test contradicts the task. The tester decides, without seeing this work; it waits aside
    shutil.copy(keep / 'patch', R / 'waiting.patch'); (R / f'notes-{role}.md').write_text(old); end(4, 'old-tests', why=old[:600], **info)
told = (keep / 'notes.md').read_text() if (keep / 'notes.md').exists() else ''
mine = [f for f in E_['files'] if any(place.hits(f, d) for d in r.get('explains', [])) and os.path.lexists(proj / f)]
paths = {f for f in git('ls-files', '-z').stdout.split('\0') if f} | set(E_['files'])
silent = [f for f in mine if not spoken_of(f, told, paths)]
if silent:
    shutil.copy(keep / 'patch', R / f'unnamed-{role}.patch')
    kept.write_text(json.dumps({'version': head, 'task': asked_for, 'asked': unnamed['asked'] + 1 if unnamed else 0, 'patch': str(R / f'unnamed-{role}.patch'), 'files': E_['files'], 'deleted': E_['deleted'], 'notes': told, 'silent': silent}, ensure_ascii=False))
    end(7, 'unnamed', why=f'changed or deleted without a word in the notes: {silent}', **info)
if mine: log('old-files', changed=[f for f in mine if f not in E_['deleted']], deleted=[f for f in mine if f in E_['deleted']])
if E_['files']:
    a = git('apply', '--index', str(keep / 'patch'))
    if a.returncode: kept.unlink(missing_ok=True); end(4, 'refused-result', why=a.stderr[-200:], **info)
    git('commit', '-qm', role.split('-')[0])
if (keep / 'notes.md').exists(): shutil.copy(keep / 'notes.md', R / f'notes-{role}.md')
for f in (kept, R / f'unnamed-{role}.patch', R / f'refused-{role}.md'): f.unlink(missing_ok=True)
if code_review:
    entry = review.record(R, J, head, keep.parent.name, completed + 1)
    info['review_round'] = entry['round']
    unclear = review.unclear(J) if J['verdict'] == 'undecided' else []
    judge(J['verdict'], 'The acceptor could not find out whether your change caused these defects. Find out, and repair only what it caused:\n\n' + review.describe(unclear) if unclear else review.describe(review.blockers(J)))
    review.journal(R, include_blockers=review.exhausted(R))
elif J:
    judge(J['verdict'], J.get('report', ''))
if not tongue.english((told or '') + '\n' + (report if J else '')): log('tongue', why='wrote to the agents in another language')  # nothing is redone for it: that would cost more
end(0, 'done', version=git('rev-parse', '--short', 'HEAD').stdout.strip(), files=E_['files'], **info)
