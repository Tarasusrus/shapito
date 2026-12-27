"""Do whole instructions reach the model? Is what a role may not do refused? Every line must say ok. Usage: roles_check.py PREFIX"""
import json, os, subprocess, sys, pathlib, concurrent.futures as cf, glob
C = pathlib.Path(__file__).resolve().parent; F = C.parent; sys.path.insert(0, str(F)); import place; os.environ['SHPT_CHECKS'] = '1'; P = sys.argv[1]; bad = 0
def step(run, role, plan, base='project'):
    p = subprocess.run([sys.executable, F / 'step.py', P + run, role, 'TASK-TEXT', '--plan', C / f'plans/{plan}.json'], capture_output=True, text=True, env={**os.environ, 'BASE': base})
    return json.loads(p.stdout) if p.stdout else {'outcome': p.stderr[-300:]}
def heard(run, role): return json.dumps(json.load(open(sorted(glob.glob(f'{place.RUNS}/{P}{run}/[0-9]*-{role}/out/heard.json'))[-1])), ensure_ascii=False)
def said(ok, what, more=''):
    global bad; bad += not ok; print('ok  ' if ok else 'FAIL', what, '' if ok else more)
def whole(run, role):
    text = open(F.parent / json.load(open(place.find('roles', f'{role}.json')))['instruction']).read().strip(); h = heard(run, role)
    return json.dumps(text, ensure_ascii=False)[1:-1] in h or json.dumps(json.dumps(text, ensure_ascii=False)[1:-1], ensure_ascii=False)[1:-1] in h
with cf.ThreadPoolExecutor(8) as ex:
    j = {k: ex.submit(step, *k) for k in [('a', 'architect', 'architect'), ('c', 'acceptor', 'acceptor-accept'), ('d', 'acceptor-claude', 'claude-acceptor'), ('e', 'coder-codex', 'codex-coder'), ('f', 'coder-practice', 'coder-good'), ('g', 'broken-practice', 'coder-good'), ('h', 'acceptor', 'acceptor-breaks', 'project-ok')]}
    n = ex.submit(lambda: (step('n', 'tester', 'tester-notes'), step('n', 'coder', 'coder-tests'), step('n', 'coder', 'coder-good')))
    r = {k[0]: v.result() for k, v in j.items()}; t, c1, c2 = n.result()
for run, role in (('a', 'architect'), ('n', 'tester'), ('n', 'coder'), ('c', 'acceptor'), ('e', 'coder-codex'), ('d', 'acceptor-claude')): said(whole(run, role), f'the whole instruction reached {role}')
said('MARK-PRACTICE-EXAMPLE' in heard('f', 'coder-practice'), 'a practice reached the coder who has it'); said('MARK-PRACTICE' not in heard('n', 'coder'), 'and not the one who does not')
said(r['g']['outcome'] == 'refused', 'an unknown practice: not started', r['g'])
said(c1['outcome'] == 'refused-result' and 'test_calc.py' in c1['why'], 'the coder rewrote a test: refused', c1); said(c2['outcome'] == 'done', 'the coder without that: taken', c2)
b = [open(x).read() for x in sorted(glob.glob(f'{place.RUNS}/{P}n/[0-9]*-coder/brief.md'))]
said(all('MARK-TESTER-NOTES' in x for x in b), 'the notes of the tester reached the coder'); said('files outside the role' in b[1], 'the reason of the return too')
said('MARK-TESTER' not in ''.join(open(x).read() for x in glob.glob(f'{place.RUNS}/{P}[ch]/[0-9]*/brief.md')), 'the acceptor does not see reports')
said(r['h']['outcome'] == 'done' and r['h']['files'] == [], 'the acceptor broke its copy: nothing left it', r['h'])
sys.exit(bad > 0)
