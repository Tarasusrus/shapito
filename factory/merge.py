#!/usr/bin/env python3
"""Gate and deliver the checked version to a local branch.
At the review limit, a checked version is saved with its open findings if it was rejected
or if it is a task and it stayed unclear whether a critical defect is new:
the review of the whole part looks at it again. Elsewhere the owner decides."""
import json, pathlib, subprocess, sys, tempfile, time, place, review
R = place.RUNS / sys.argv[1]; mode = sys.argv[2]
v = json.loads((R / 'verdict').read_text()) if (R / 'verdict').exists() else None
h = subprocess.run(['git', '-C', R / 'project', 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip()
def judged():
    """Since the owner's last words both the check and the judge have seen this very version."""
    E = [json.loads(l) for l in open(R / 'journal.jsonl')]; back = max([i for i, e in enumerate(E) if e['event'] == 'returned'], default=-1)
    seen = {e['role'] for e in E[back + 1:] if e['event'] == 'end' and e['outcome'] == 'done' and e.get('version') and h.startswith(e['version'])}
    return 'check' in seen and any(r.startswith('acceptor') for r in seen)
path = json.loads((R / 'order.json').read_text())['order'].get('path') if (R / 'order.json').exists() else ''
head = h
ledger = review.history(R)
checkpoint = R / 'review-limit'
at_limit = path != 'spec' and review.exhausted(R)
if at_limit and (R / 'owner-review-hold').exists():
    sys.exit('the owner returned this version after the review budget was spent')
limited = False
if at_limit and ledger and (ledger[-1]['verdict'] == 'reject' or path == 'task' and review.unclear(ledger[-1])):
    # The latest repair may have failed its tests. Keep it in the run and
    # select the candidate the acceptor actually checked.
    candidate = ledger[-1]['version']
    ancestor = subprocess.run(['git', '-C', R / 'project', 'merge-base', '--is-ancestor', candidate, h]).returncode == 0
    if ancestor:
        h = candidate
        v = {'verdict': ledger[-1]['verdict'], 'version': h}
        limited = True
elif at_limit and not ledger and v == {'verdict': 'reject', 'version': h}:
    # Older runs only saved the last verdict and their role receipts.
    limited = judged()
if v is None:
    sys.exit('nobody has judged this version')
if not limited and (v['version'] != h or v['verdict'] != 'accept' and (path == 'task' or not judged())):
    (R / 'nothing-to-show').write_text(''); sys.exit(f'not accepted: {v}, now {h[:7]}')
def verify_passports(project):
    for scope in place.passport_scopes(sys.argv[1], path):
        result = place.archive_passports(project, '-verify', '-work', scope)
        if result.returncode:
            sys.exit(result.stdout + result.stderr)

if mode == 'gate':
    if h == head:
        verify_passports(R / 'project')
    else:
        # The retained, checked candidate may predate the final attempt.
        with tempfile.TemporaryDirectory() as tmp:
            candidate = pathlib.Path(tmp) / 'candidate'
            cmd = ['git', '-C', str(R / 'project'), '-c', 'core.hooksPath=/dev/null', 'worktree']
            subprocess.run([*cmd, 'add', '--quiet', '--detach', candidate, h], check=True)
            try:
                verify_passports(candidate)
            finally:
                subprocess.run([*cmd, 'remove', '--force', candidate], check=True)
    (R / 'approved-version').write_text(h)
    (R / 'approved-head').write_text(head)
    if limited:
        review.journal(R, include_blockers=True)
        if not ledger:
            review.write_rows(R / 'remarks.jsonl', [{'version': h, 'report': (R / 'notes').read_text()}])
        checkpoint.write_text(h)
    else:
        checkpoint.unlink(missing_ok=True)
    print(h[:7])
    sys.exit()
if (R / 'approved-version').read_text() != h or (R / 'approved-head').exists() and (R / 'approved-head').read_text() != head:
    sys.exit('changed after the gate')
if v['verdict'] != 'accept':
    with open(R / 'journal.jsonl', 'a') as f:
        f.write(json.dumps({'at': round(time.time(), 2), 'role': 'shapito' if limited else 'owner',
                            'event': 'review-limit' if limited else 'took-against',
                            'verdict': v['verdict'], 'version': h[:7]}) + '\n')
if not (R / 'project-path').exists():  # the checks have no project of the owner
    if not (R / 'delivered').exists():
        subprocess.run(['git', 'clone', '-q', '--no-checkout', R / 'project', R / 'delivered'], check=True)
    subprocess.run(['git', '-C', R / 'delivered', 'checkout', '-q', '--detach', h], check=True)
    sys.exit()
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
