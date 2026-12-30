"""Do whole instructions reach the model? Is what a role may not do refused? Every line must say ok. Usage: roles_check.py PREFIX"""
import base64, json, os, subprocess, sys, pathlib, concurrent.futures as cf, glob
C = pathlib.Path(__file__).resolve().parent; F = C.parent; sys.path.insert(0, str(F)); import place, prompt; os.environ['SHPT_CHECKS'] = '1'; P = sys.argv[1]; bad = 0
def step(*a, **k):
    """A sandbox that did not start is tried again, as the processes do."""
    for _ in range(3):
        r = once(*a, **k)
        if r['outcome'] != 'broke': break
    return r
def once(run, role, plan, base='project'):
    p = subprocess.run([sys.executable, F / 'step.py', P + run, role, 'TASK-TEXT', '--plan', plan if plan.startswith('/') else C / f'plans/{plan}.json'], capture_output=True, text=True, env={**os.environ, 'BASE': base})
    return json.loads(p.stdout) if p.stdout else {'outcome': p.stderr[-300:]}
def heard(run, role): return json.dumps(json.load(open(sorted(glob.glob(f'{place.RUNS}/{P}{run}/[0-9]*-{role}/out/heard.json'))[-1])), ensure_ascii=False)
def said(ok, what, more=''):
    global bad; bad += not ok; print('ok  ' if ok else 'FAIL', what, '' if ok else more)
def whole(run, role):
    text = prompt.Sources().read(F.parent / json.load(open(place.find('roles', f'{role}.json')))['instruction']).strip(); h = heard(run, role)
    return json.dumps(text, ensure_ascii=False)[1:-1] in h or json.dumps(json.dumps(text, ensure_ascii=False)[1:-1], ensure_ascii=False)[1:-1] in h
import tempfile; plans = pathlib.Path(tempfile.mkdtemp())
def own(text): f = plans / f'{len(text)}.json'; f.write_text(json.dumps([{'tool': 'Bash', 'input': {'command': f'echo "{text}" > test_mine.py; stage tests', 'description': 'x'}}, {'say': 'done receipt tests: @RECEIPT@'}])); return str(f)
def told(run, role, plan):  # the owner has sent the work back
    d = place.RUNS / (P + run); d.mkdir(exist_ok=True); (d / 'owner-said.md').write_text('- OWNER-WORDS-42\n'); return step(run, role, plan, 'project-ok')
def worth(run, **row): d = place.RUNS / (P + run); d.mkdir(parents=True, exist_ok=True); (d / 'effort.json').write_text(json.dumps(row))
def asked(run, role):  # what the program itself asked the model for, and what the journal says about it
    told = [json.load(open(x)) for x in sorted(glob.glob(f'{place.RUNS}/{P}{run}/[0-9]*-{role}/out/asked.json'))]; wrote = [e for e in map(json.loads, open(place.RUNS / (P + run) / 'journal.jsonl')) if e['role'] == role and e['event'] == 'start']
    return [(x['model'], x['depth']) for x in told], [(e['model'], e.get('depth')) for e in wrote]
def once_each(run, role): return tuple(map(set, asked(run, role)))  # a launch that broke is repeated
T = json.load(open(F / 'effort.json')); worth('n', level='light', **T['light']); deep = {**T['strict'], 'claude': 'high', 'codex': 'high'}; worth('w', level='strict', **deep); worth('d', level='strict', **deep); worth('z', **{**T['light'], 'models': {'coder': 'gpt-6.2-sol'}}); worth('v', level='light', reviews=1)
with cf.ThreadPoolExecutor(8) as ex:
    j = {k: ex.submit(step, *k) for k in [('a', 'architect', 'architect'), ('c', 'acceptor', 'acceptor-accept'), ('d', 'acceptor-claude', 'claude-acceptor'), ('e', 'coder-codex', 'codex-coder'), ('f', 'coder-practice', 'coder-good'), ('g', 'broken-practice', 'coder-good'), ('z', 'coder', 'coder-good'), ('h', 'acceptor', 'acceptor-breaks', 'project-ok')]}
    n = ex.submit(lambda: (step('n', 'tester', 'tester-notes'), step('n', 'coder', 'coder-tests'), step('n', 'coder', 'coder-good')))
    m = ex.submit(lambda: (step('m', 'coder', own('assert 1'), 'project-ok'), step('m', 'coder', own('assert 1 # better'), 'project-ok'))); w = [ex.submit(told, *x) for x in (('w', 'acceptor', 'acceptor-accept'), ('v', 'tester-old', 'tester-keeps'))]
    r = {k[0]: v.result() for k, v in j.items()}; t, c1, c2 = n.result(); m = m.result(); [x.result() for x in w]
for run, role in (('a', 'architect'), ('n', 'tester'), ('n', 'coder'), ('c', 'acceptor'), ('e', 'coder-codex'), ('d', 'acceptor-claude')): said(whole(run, role), f'the whole instruction reached {role}')
said('MARK-PRACTICE-EXAMPLE' in heard('f', 'coder-practice'), 'a practice reached the coder who has it'); said('MARK-PRACTICE' not in heard('n', 'coder'), 'and not the one who does not')
said(r['g']['outcome'] == 'refused', 'an unknown practice: not started', r['g'])
said(once_each('n', 'coder') == ({('claude-sonnet-5-6', 'medium')},) * 2, 'the coder of a light work: its own model and depth, the same after a return', asked('n', 'coder'))
said(once_each('w', 'acceptor') == ({('gpt-6.2-sol', 'high')},) * 2, 'the acceptor of a work with a greater depth thinks deeper', asked('w', 'acceptor')); said(once_each('d', 'acceptor-claude') == ({('claude-opus-5-6', 'high')},) * 2, 'and so does Claude', asked('d', 'acceptor-claude'))
said(once_each('c', 'acceptor') == ({('gpt-6.2-sol', 'low')}, {('gpt-6.2-sol', None)}) and once_each('a', 'architect') == once_each('v', 'tester-old') == ({('claude-opus-5-6', 'medium')}, {('claude-opus-5-6', None)}), 'a work without a depth runs as before', (asked('c', 'acceptor'), asked('a', 'architect'), asked('v', 'tester-old')))
limit = lambda run: {e['minutes'] for e in map(json.loads, open(place.RUNS / (P + run) / 'journal.jsonl')) if e['event'] == 'start'}
said((limit('w'), limit('c')) == ({20}, {10}), 'who thinks deeper has more time', (limit('w'), limit('c')))
said(r['z']['outcome'] == 'refused' and not asked('z', 'coder')[1], 'a model of the other vendor: not started', r['z'])
said(c1['outcome'] == 'refused-result' and 'test_calc.py' in c1['why'], 'the coder rewrote a test: refused', c1); said(c2['outcome'] == 'done', 'the coder without that: taken', c2)
b = [open(x).read() for x in sorted(glob.glob(f'{place.RUNS}/{P}n/[0-9]*-coder/brief.md'))]
said(all('MARK-TESTER-NOTES' in x for x in b), 'the notes of the tester reached the coder'); said('files outside the role' in b[1], 'the reason of the return too')
said('MARK-TESTER' not in ''.join(open(x).read() for x in glob.glob(f'{place.RUNS}/{P}[ch]/[0-9]*/brief.md')), 'the acceptor does not see reports')
said(r['h']['outcome'] == 'done' and r['h']['files'] == [], 'the acceptor broke its copy: nothing left it', r['h'])
said([x['outcome'] for x in m] == ['done'] * 2, 'the coder corrects their own test in the second round', m)
said(all('OWNER-WORDS-42' in open(glob.glob(f'{place.RUNS}/{P}{x}/[0-9]*/brief.md')[0]).read() for x in 'wv'), 'the words of the owner reached the acceptor and the tester')
mail = base64.urlsafe_b64encode(b'{"email": "a@b.c", "exp": 1, "https://api.openai.com/auth": {"chatgpt_account_id": "i", "user_id": "u"}}').decode().rstrip('=')
(plans / 'auth.json').write_text(json.dumps({'OPENAI_API_KEY': 'KEY-1', 'tokens': {'id_token': f'h.{mail}.SIGN', 'access_token': 'KEY-2', 'refresh_token': 'KEY-3', 'account_id': 'i', 'login_owner_id': 'OWNER'}})); place.CODEX = plans
a, key = place.codex_login(); a = json.dumps(a) + str(base64.urlsafe_b64decode(a['tokens']['id_token'].split('.')[1] + '=='))
said(key == 'KEY-2' and not any(x in a for x in ('KEY-', 'SIGN', 'OWNER', 'a@b.c', 'user_id')), 'the login in the sandbox holds no key, name or e-mail')
sys.exit(bad > 0)
