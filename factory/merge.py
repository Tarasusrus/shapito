#!/usr/bin/env python3
"""Gate and deliver the checked version to a local branch.
At the review limit the version is the last one the reviewer saw. A task saves it by itself only if
nothing returns the work; with a blocking defect the owner says whether it is debt. Elsewhere the owner decides."""
import json, os, pathlib, subprocess, sys, tempfile, time, place, registry, review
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
by_itself = path == 'task'
checkpoint = R / ('review-limit' if by_itself else 'owner-decides')
at_limit = path != 'spec' and review.exhausted(R)
if at_limit and (R / 'owner-review-hold').exists():  # written by versions before 0.3.2
    sys.exit('the owner returned this version after the review budget was spent')
limited = False
if at_limit and ledger and (not by_itself or ledger[-1]['verdict'] != 'accept'):
    # The latest repair may have failed its tests: the candidate is what the reviewer saw.
    seen = {'verdict': ledger[-1]['verdict'], 'version': ledger[-1]['version']}
    ancestor = subprocess.run(['git', '-C', R / 'project', 'merge-base', '--is-ancestor', seen['version'], h]).returncode == 0
    if ancestor:
        limited = seen['verdict'] != 'accept' or v != seen
        h, v = seen['version'], seen
elif at_limit and not ledger and v == {'verdict': 'reject', 'version': h}:
    # Older runs only saved the last verdict and their role receipts.
    limited = judged()
if v is None:
    (R / 'nothing-to-show').write_text(''); sys.exit('nobody has judged this version')
# Do not trust a stale or malformed accepted ledger when retrying gate or deliver,
# including ledgers written by versions before the criterion scope was enforced.
def criterion_refusal(why):
    (R / 'escalated').write_text('ESCALATED'); (R / 'nothing-to-show').write_text('')
    for approval in ('approved-version', 'approved-head'):
        (R / approval).unlink(missing_ok=True)
    sys.exit('ESCALATED: ' + why)
try:
    required = review.expected(R)
    if required is not None:
        if ledger:
            last = ledger[-1]
            if last.get('version') != v['version'] or last.get('verdict') != v['verdict']:
                criterion_refusal('the reviewed version or verdict differs from the candidate')
            if why := review.criteria_error(last, required):
                criterion_refusal(why)
        elif v['verdict'] == 'accept':
            # The approved plan may explicitly skip a review for a simple task,
            # but there must be an actual successful check-alone on this version.
            events, _ = review.since_return(R)
            if not (review.task_receipt_covers(R, required) and path == 'task' and (R / 'reviewed').is_file() and (R / 'reviewed').read_text() == 'no'
                    and any(e.get('role') == 'check-alone' and e.get('event') == 'end' and e.get('outcome') == 'done'
                            and e.get('version') and h.startswith(e['version'])
                            and (not any(c.startswith('TC-') for c in required) or
                                 e.get('checked_version') == h and e.get('check_command') == json.loads((R / 'order.json').read_text())['order']['check']) for e in events)):
                criterion_refusal('no structured review of the approved criteria')
        else:
            criterion_refusal('no structured review of the approved criteria')
except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
    criterion_refusal(f'criterion scope: {e}')
end = review.outcome(R)
if mode == 'gate' and end:
    with open(R / 'journal.jsonl', 'a') as f: f.write(json.dumps({'at': round(time.time(), 2), 'role': 'shapito', 'event': 'outcome', 'outcome': end}) + '\n')
# An undecided reviewer has not established that the result works. Unlike a known defect,
# lack of evidence is never a debt that a task can accept automatically.
if by_itself and v['verdict'] == 'undecided':
    details = review.undecided_details(ledger[-1]) if ledger else ''
    (R / 'escalated').write_text('ESCALATED'); (R / 'nothing-to-show').write_text('')
    for approval in ('approved-version', 'approved-head'):
        (R / approval).unlink(missing_ok=True)
    sys.exit('ESCALATED: consequential evidence is missing; the owner must resolve it:\n' + details)
# A task does not save itself with a defect that returns the work: only the owner may take it as debt.
if by_itself and at_limit and ledger and review.blockers(ledger[-1]) and not (R / 'take-as-debt').exists():
    (R / 'escalated').write_text(end); (R / 'nothing-to-show').write_text('')
    sys.exit(f'{end}: serious defects are open, the owner decides:\n' + review.describe(review.blockers(ledger[-1])))
if not limited and (v['version'] != h or v['verdict'] != 'accept' and (path == 'task' or not judged())):
    (R / 'nothing-to-show').write_text(''); sys.exit(f'not accepted: {v}, now {h[:7]}')
def changed(h):
    """How big the work came out, to compare with what was expected of it. Documents of the work are not counted; the size of a part holds that of its tasks. Requirements have none: their parts do."""
    if path == 'spec' or not (R / 'base').exists(): return {}
    p = subprocess.run(['git', '-C', R / 'project', 'diff', '--numstat', '--no-renames', '--no-ext-diff', '--no-textconv', (R / 'base').read_text().strip(), h,
                        '--', '.', ':!.sdd', ':!docs/shapito', ':!shapito-docs'], capture_output=True, text=True)
    if p.returncode: return {}
    rows = [line.split('\t') for line in p.stdout.splitlines()]; lines = lambda i: sum(int(row[i]) for row in rows if row[i] != '-')  # a binary file has no lines
    return {'size': {'files': len(rows), 'added': lines(0), 'removed': lines(1)}}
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
    (R / 'set-aside').unlink(missing_ok=True)
    if not by_itself:
        (R / 'review-limit').unlink(missing_ok=True)  # an older version left it, its process would not ask the owner
    if at_limit and ledger and not by_itself:
        # The owner looks at the project, and a repair they ask for goes on from what they saw.
        git = lambda *a: subprocess.run(['git', '-C', R / 'project', '-c', 'core.hooksPath=/dev/null', *a], check=True, capture_output=True)
        if h != head:
            git('update-ref', f'refs/attempts/{head}', head)
        git('reset', '-q', '--hard', h)
        (R / 'verdict').write_text(json.dumps(v))  # after the project: a gate that was cut off starts over
        head = h
        if review.unreviewed(R):
            (R / 'set-aside').write_text(head)  # the owner is told that the last repair did not work
    (R / 'approved-version').write_text(h)
    (R / 'approved-head').write_text(head)
    (R / 'escalated').unlink(missing_ok=True)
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
E = review.journal_of(R); back = max([i for i, e in enumerate(E) if e.get('event') == 'returned'], default=-1)
if not any(e.get('event') == 'accepted' and e.get('version') == h[:7] for e in E[back + 1:]):  # once, however often this step is repeated
    debt = by_itself and (R / 'take-as-debt').exists()  # then it was the owner's word
    who = {'at': round(time.time(), 2), 'role': 'shapito' if by_itself and not debt else 'owner'}; which = {'verdict': v['verdict'], 'version': h[:7]}
    against = [{**who, 'event': 'review-limit' if by_itself and not debt else 'took-against', **which}] if v['verdict'] != 'accept' else []
    with open(R / 'journal.jsonl', 'a') as f:
        f.write(''.join(json.dumps(e) + '\n' for e in (*against, {**who, 'event': 'accepted', **which, **changed(h)})))
def with_debt(h):
    """The delivered version carries the registry: what this work left unrepaired, beside what was there already."""
    reviews = review.history(R); open_ = [f for _, f in review.deferred(reviews).values()]
    left = review.blockers(reviews[-1]) if reviews and v['verdict'] != 'accept' else []; open_ += left  # taken at the limit with these open
    if by_itself: left = left + [f for f in review.spared(reviews) if not f.get('late')]  # the review of the part is asked to check these again
    if not open_: return h
    g = lambda *a, **k: subprocess.run(['git', '-C', R / 'project', '-c', 'user.name=factory', '-c', 'user.email=factory@local', '-c', 'core.hooksPath=/dev/null', *a], capture_output=True, text=True, check=True, **k).stdout.strip()
    with tempfile.TemporaryDirectory() as tmp:
        index = {**os.environ, 'GIT_INDEX_FILE': tmp + '/index'}; g('read-tree', h, env=index)
        try:
            name = str(registry.where(R / 'project').relative_to(R / 'project'))
            there = subprocess.run(['git', '-C', R / 'project', 'show', f'{h}:{name}'], capture_output=True, text=True)
            old = [] if there.returncode else registry.parse(there.stdout)
        except registry.Broken as e: sys.exit(str(e))
        text = registry.render(registry.add(old, open_, sys.argv[1], registry.agreed(R / 'project', sys.argv[1]), left))
        blob = g('hash-object', '-w', '--stdin', input=text)
        g('update-index', '--add', '--cacheinfo', f'100644,{blob},{name}', env=index)
        tree = g('write-tree', env=index)
    new = g('commit-tree', tree, '-p', h, input='registry\n'); g('update-ref', 'refs/shapito/debt', new)
    return new
if path != 'spec': h = with_debt(h)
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
