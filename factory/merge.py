#!/usr/bin/env python3
"""gate: is there something to show the owner. deliver: after their yes, brings it into their project. Only the version that was judged.
Work the second agent did not accept is shown too, if it passed the check of the project: only the owner may take it against the judge."""
import json, subprocess, sys, time, place
R = place.RUNS / sys.argv[1]; mode = sys.argv[2]
if not (R / 'verdict').exists(): sys.exit('nobody has judged this work')
v = json.load(open(R / 'verdict')); h = subprocess.run(['git', '-C', R / 'project', 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
def judged():
    """Since the owner's last words both the check and the judge have seen this very version."""
    E = [json.loads(l) for l in open(R / 'journal.jsonl')]; back = max([i for i, e in enumerate(E) if e['event'] == 'returned'], default=-1)
    seen = {e['role'] for e in E[back + 1:] if e['event'] == 'end' and e['outcome'] == 'done' and e.get('version') and h.startswith(e['version'])}
    return 'check' in seen and any(r.startswith('acceptor') for r in seen)
part = (R / 'order.json').exists() and json.loads((R / 'order.json').read_text())['order'].get('path') == 'task'  # no person looks at a single task, so nobody may take it against the judge
if v['version'] != h or v['verdict'] != 'accept' and (part or not judged()):
    (R / 'nothing-to-show').write_text(''); sys.exit(f'not accepted: {v}, now {h[:7]}')
if mode == 'gate': print(h[:7]); (R / 'approved-version').write_text(h); sys.exit()
if (R / 'approved-version').read_text() != h: sys.exit('changed after the gate')
if v['verdict'] != 'accept':
    with open(R / 'journal.jsonl', 'a') as f: f.write(json.dumps({'at': round(time.time(), 2), 'role': 'owner', 'event': 'took-against', 'verdict': v['verdict'], 'version': h[:7]}) + '\n')
if not (R / 'project-path').exists(): subprocess.run(['git', 'clone', '-q', R / 'project', R / 'delivered'], check=True); sys.exit()  # the checks have no project of the owner
# One commit on a branch of its own, by the owner's name. Their branch, files and index are not touched.
P = (R / 'project-path').read_text(); g = lambda *a, **k: subprocess.run(['git', '-C', P, *a], capture_output=True, text=True, check=True, **k).stdout.strip()
base = (R / 'base').read_text(); o = json.loads((R / 'order.json').read_text()); name = 'shapito/' + sys.argv[1]
if o['order']['path'] == 'spec': import papers; w = papers.Papers(sys.argv[1]); h = w.signed(); o['say'] = w.title()
if o['order']['path'] == 'story': import plan; o['say'] = plan.Plan(sys.argv[1]).story()['title']
there = subprocess.run(['git', '-C', P, 'rev-parse', '-q', '--verify', f'refs/heads/{name}'], capture_output=True, text=True).stdout.strip()
if there:  # ours from a delivery that was cut off, or somebody else's
    same = [g('rev-parse', there + '^{tree}'), subprocess.run(['git', '-C', P, 'rev-parse', '-q', '--verify', there + '~1'], capture_output=True, text=True).stdout.strip()] == [subprocess.run(['git', '-C', R / 'project', 'rev-parse', h + '^{tree}'], capture_output=True, text=True).stdout.strip(), base]
    if not same: sys.exit(f'the branch {name} is already there')
    (R / 'delivered').write_text(name); print(name); sys.exit()
g('fetch', '-q', '--no-tags', '--no-write-fetch-head', str(R / 'project'), h)
c = g('commit-tree', h + '^{tree}', '-p', base, input=(o.get('say') or o['order']['task']).strip() + '\n'); g('update-ref', 'refs/heads/' + name, c, '0' * 40); (R / 'delivered').write_text(name); print(name)
