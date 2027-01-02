"""Review history and the limits of a code task, independent of DAG retries."""

import fcntl
import json
import os
import re
import tempfile
import time

import effort
import registry

ROLES = {'acceptor', 'acceptor-claude'}
MAX_REVIEWS = 3  # for a work without a level of effort
MAX_REPAIRS = 2
MAX_BROKEN = 3  # launches of a reviewer or a check in a row without an answer
ORIGINS = {'introduced', 'exposed', 'existing', 'unknown'}
AREAS = {'spec': 'ТЗ', 'quality': 'качество кода', 'edges': 'краевые случаи'}
CASES = {'required', 'recorded', 'constructed', 'unknown'}
PASS = 5  # a defect scored lower returns the work
MAX_MINUTES = 180  # of agents' time on one work, and MAX_MTOKENS of tokens, looked at between steps; the level may say otherwise
MAX_MTOKENS = 30
ONE_CAUSE = 3  # so many different serious defects of one cause ask for another design, not another repair


def rows(path):
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        try:
            yield json.loads(line)
        except ValueError:
            continue  # a process can die during an append


def history(run):
    return list(rows(run / 'reviews.jsonl'))


def journal_of(run):
    return list(rows(run / 'journal.jsonl'))


def counts(run):
    """Reviews that gave an answer and repairs that gave a result. A launch that broke is neither."""
    events = journal_of(run)
    legacy = sum(e.get('role') in ROLES and e.get('event') == 'end'
                 and e.get('outcome') == 'done' and bool(e.get('version'))
                 and not e.get('review_round') for e in events)
    repairs, open_repair = 0, False
    for e in events:
        if e.get('role') != 'coder':
            continue
        if e.get('event') == 'start':
            open_repair = bool(e.get('repair'))
        elif e.get('event') == 'end':
            repairs += open_repair and e.get('outcome') in RESULTS
            open_repair = False
    return len(history(run)) + legacy, repairs


def caps(run):
    """How many reviews and repairs this work may have. Words of the owner at the limit add one of each."""
    granted = [e['review_caps'] for e in journal_of(run) if e.get('review_caps')]
    if granted:
        return granted[-1]['reviews'], granted[-1]['repairs']
    # The level limits the reviews. A repair that fails its tests is no review, the author may correct it.
    return (effort.of(run) or {'reviews': MAX_REVIEWS})['reviews'], MAX_REPAIRS


RESULTS = ('done', 'refused-result', 'old-tests')  # how a try of the coder ends when it gave something


def pending(run):
    """Whether the last work of the coder still waits for its check or its review: whoever broke, it was not the work."""
    waits, silent = False, 0
    for e in journal_of(run):
        role, kind, outcome = e.get('role'), e.get('event'), e.get('outcome')
        if kind == 'returned' or role in ROLES and kind == 'end' and outcome == 'done':
            waits = False
        elif role == 'coder' and kind == 'start':
            waits = False
        elif role == 'coder' and kind == 'end' and outcome != 'review-limit':
            waits, silent = outcome in ('done', 'old-tests'), 0
        elif role in ('check', 'check-alone') and kind == 'end' and outcome in ('broke', 'refused'):
            silent += 1
            waits = waits and silent < MAX_BROKEN  # a check that never answers: it may be the work after all
        elif role in ('check', 'check-alone') and kind == 'end':
            waits = role == 'check' and outcome == 'done'
    return waits


def unreviewed(run):
    """Whether the coder gave something after the last answer of a reviewer."""
    given = False
    for e in journal_of(run):
        if e.get('event') == 'end' and e.get('outcome') in RESULTS:
            if e.get('role') in ROLES:
                given = False
            elif e.get('role') == 'coder':
                given = True
    return given


def stuck(run):
    """The reviewer broke too often in a row. Only a yes of the owner starts it again."""
    broken = 0
    for e in journal_of(run):
        if e.get('role') in ROLES and e.get('event') == 'start':
            broken += 1
        elif e.get('role') in ROLES and e.get('event') == 'end' and e.get('outcome') == 'done' \
                or e.get('event') == 'review-again':
            broken = 0
    return broken >= MAX_BROKEN


def since_return(run):
    """What happened after the owner's last words: their words open the budget and the count of causes anew."""
    events = journal_of(run)
    last = max((i for i, e in enumerate(events) if e.get('event') == 'returned'), default=-1)
    return events[last + 1:], events[last].get('after', 0) if last >= 0 else 0


def over_budget(run):
    events, _ = since_return(run)
    ended = [e for e in events if e.get('event') == 'end']
    minutes = sum(e.get('sec') or 0 for e in ended) / 60
    tokens = sum((e.get('usage') or {}).get(k) or 0 for e in ended for k in ('in', 'out'))
    row = effort.of(run) or {}
    return minutes >= row.get('minutes', MAX_MINUTES) or tokens >= row.get('mtokens', MAX_MTOKENS) * 10**6


def one_cause(run):
    """The cause the last review still returns the work for, after it showed itself in too many different defects."""
    seen = {}
    for entry in history(run)[since_return(run)[1]:]:
        for finding in blockers(entry):
            if (cause := registry.cause_key(finding)) and (case := registry.case_key(finding)) and registry.confirmed(finding):
                seen.setdefault(cause, set()).add(case)
    now = {registry.cause_key(f) for f in blockers(history(run)[-1])} if seen else set()
    return next((root for root, ids in seen.items() if len(ids) >= ONE_CAUSE and root in now), None)


def identities_told(previous):
    seen = {}
    for entry in previous:
        for f in entry['findings']:
            if f.get('identity'):
                cause = registry.cause_key(f)
                seen.setdefault(cause, set()).add(registry.case_key(f))
    return '\n'.join(f"{cause}: known cases {', '.join(sorted(cases))}" for cause, cases in seen.items())


def redesigned(run):
    """Whether another design for this cause was tried since the owner's last words: a reviewer has seen what came of it."""
    root, seen = one_cause(run), len(history(run))
    return any(e.get('event') == 'redesign' and e.get('cause') == root and seen > e.get('after', 0) for e in since_return(run)[0])


def redesign(run):
    """What the author is told when one cause keeps coming back: another design, not another patch."""
    root = one_cause(run)
    if root is None:
        return ''
    every = {f['id']: f for entry in history(run)[since_return(run)[1]:] for f in blockers(entry) if registry.cause_key(f) == root}
    return (f'These are different defects of one cause, «{root}». Do not patch the last one: change the design so that the whole class cannot happen, '
            'for example allow what is known instead of forbidding what was found, or use a standard parser instead of your own.\n\n' + describe(list(every.values())))


def exhausted(run):
    reviews, repairs = counts(run)
    most, most_repairs = caps(run)
    # A repair still gets the check and the review it was made for.
    if reviews >= most:
        return True
    return not pending(run) and (repairs >= most_repairs or bool(reviews) and (over_budget(run) or one_cause(run) is not None and redesigned(run)))


def outcome(run):
    """How the work stands, said by the program. Spent budget never turns a blocking defect into acceptance."""
    reviews = history(run)
    if not reviews:
        return None
    last = reviews[-1]
    if last['verdict'] == 'accept':
        if any(row['status'] != 'met' for row in last.get('criteria', ())) and any(row['id'].startswith('TC-') for row in last.get('criteria', ())):
            return 'ESCALATED'
        return 'ACCEPTED_WITH_FINDINGS' if last['findings'] else 'ACCEPTED'
    if last['verdict'] == 'undecided':
        return 'ESCALATED'  # missing consequential evidence is not a non-blocking finding
    if blockers(last):
        return 'REDESIGN' if one_cause(run) else 'ESCALATED' if exhausted(run) else 'REWORK'
    if any(row['status'] == 'unchecked' for row in last.get('criteria', ())):
        return 'ESCALATED'
    return 'ACCEPTED_WITH_FINDINGS' if exhausted(run) else 'REWORK'  # old reject records without blockers


def undecided_details(answer):
    """Keep the evidence a reviewer could not obtain available to the owner and the next attempt."""
    missing = [f"{row['id']}: {row['evidence']}" for row in answer.get('criteria', ()) if row['status'] == 'unchecked']
    uncertain = [f for f in answer.get('findings', ()) if f.get('origin') == 'unknown' and f.get('severity') == 'critical']
    return '\n'.join(filter(None, [answer.get('owner', ''), *missing, describe(uncertain)]))


def returned(run, why, head, **mark):
    """The owner sent the work back: their words become the verdict and the notes, and buy a repair and a review."""
    (run / 'verdict').write_text(json.dumps({'verdict': 'reject', 'version': head}))
    last = history(run)[-1:]
    still = describe(blockers(last[0])) if last else ''  # the owner may only say "repair what was found"
    if last and last[0]['verdict'] == 'undecided':
        still = '\n'.join(filter(None, (still, undecided_details(last[0]))))
    (run / 'notes').write_text('The owner sent the work back, their words are above.' + (f'\n\nWhat the last review found, still open unless the owner says otherwise:\n\n{still}' if still else ''))
    with open(run / 'owner-said.md', 'a') as f:
        f.write('- ' + why + '\n')
    for name in ('owner-decides', 'set-aside', 'escalated', 'take-as-debt'):
        (run / name).unlink(missing_ok=True)
    for path in run.glob('made-*'):
        path.unlink()
    reviews, repairs = counts(run)
    most, most_repairs = caps(run)
    spent = reviews >= most or repairs >= most_repairs  # time, tokens and causes open anew with the event itself
    more = {'review_caps': {'reviews': reviews + 1 if reviews >= most else most,  # what is not used up stays
                            'repairs': repairs + 1 if repairs >= most_repairs or reviews >= most else most_repairs}} if spent else {}  # at the limit their words buy one repair and one review
    with open(run / 'journal.jsonl', 'a') as f:  # last: whoever finds this line finds everything above done
        f.write(json.dumps({'at': round(time.time(), 2), 'role': 'owner', 'event': 'returned', **mark, 'version': head[:7], 'why': why, 'after': len(history(run)), **more}, ensure_ascii=False) + '\n')


def lock(run):
    handle = (run / 'review.lock').open('a')
    fcntl.flock(handle, fcntl.LOCK_EX)
    return handle


def has_keys(value, fields):
    return isinstance(value, dict) and value.keys() == set(fields.split())


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def expected(run):
    """The factory's structured order and approved plan, never the reviewer's list.
    Old free-text orders have no machine-readable criterion scope."""
    f = run / 'order.json'
    if not f.exists():
        return None
    w = json.loads(f.read_text())
    path = w['order'].get('path')
    if path not in ('story', 'task') or 'spec' not in w:
        return None
    from plan import Plan
    name = run.name
    if path == 'task':
        match = re.fullmatch(r'(.+-s[1-9]\d*)-t([1-9]\d*)-[1-9]\d*', name)
        if not match:
            raise ValueError('the task order has no part and task number')
        part, k = match.group(1), int(match.group(2))
    else:
        part, k = name, None
    p = Plan(part); p.P = run / 'project'
    required, _ = p.review_scope(k)
    version = w.get('review_scope_version')
    if 'review_scope_version' in w:
        if type(version) is not int or version != 1 or 'review_criteria' not in w:
            raise ValueError('unknown or incomplete review scope version')
        if k is not None:
            checks = p.task_checks(k)
            if not checks: raise ValueError('approved task has no checks')
            required += list(checks)
    if 'review_criteria' in w and w['review_criteria'] != required:
        raise ValueError('the criterion scope differs from the approved order')
    return required


def task_receipt_covers(run, required):
    if not any(c.startswith('TC-') for c in required):
        return True  # the legacy path already has its own exact-version receipt check
    from plan import Plan, check_covers_task
    w = json.loads((run / 'order.json').read_text())
    part, tail = run.name.rsplit('-t', 1); k = int(tail.split('-')[0])
    p = Plan(part); p.P = run / 'project'
    d = p.data('tasks')
    return w['order']['check'] == d['check'] and check_covers_task(d, d['tasks'][k - 1])


def criteria_error(answer, required):
    """Check the structured scope and statuses, including persisted reviews before delivery."""
    if required is None:
        return ''
    rows = answer.get('criteria')
    if not isinstance(rows, list) or any(not has_keys(row, 'id status evidence') or
            not all(nonempty(row[k]) for k in row) or row['status'] not in ('met', 'failed', 'unchecked') for row in rows):
        return 'invalid criterion records'
    ids = [row['id'] for row in rows]
    if len(ids) != len(set(ids)):
        return 'duplicate criterion'
    missing, unknown = set(required) - set(ids), set(ids) - set(required)
    if missing or unknown:
        return f'criterion scope differs from the approved plan: missing {sorted(missing)}, unknown {sorted(unknown)}'
    failed = {row['id'] for row in rows if row['status'] == 'failed'}
    unchecked = {row['id'] for row in rows if row['status'] == 'unchecked'}
    if answer.get('verdict') == 'accept' and (failed or unchecked):
        return f'accept requires all approved criteria met: failed {sorted(failed)}, unchecked {sorted(unchecked)}'
    if failed - {f['criterion_id'] for f in blockers(answer)}:
        return 'a failed approved criterion needs a linked blocking finding; lack of evidence is unchecked'
    return ''


def validate(answer, known=None, required=None, identities=False):
    """Check relationships the provider schema cannot encode, and validate fallback JSON.
    `known` is (earlier reviews, the registry, the contract): with it the program marks what may not return the work."""
    if not has_keys(answer, 'verdict receipt criteria findings owner'):
        return 'expected verdict, receipt, criteria, findings and owner'
    if answer['verdict'] not in ('accept', 'reject', 'undecided'):
        return 'invalid verdict'
    if not all(nonempty(answer[k]) for k in ('receipt', 'owner')):
        return 'missing receipt or owner summary'
    if not isinstance(answer['criteria'], list) or not isinstance(answer['findings'], list):
        return 'criteria and findings must be lists'
    criteria = set()
    for row in answer['criteria']:
        if not has_keys(row, 'id status evidence') or not all(nonempty(row[k]) for k in row):
            return 'invalid criterion'
        if row['id'] in criteria or row['status'] not in ('met', 'failed', 'unchecked'):
            return 'duplicate criterion or invalid criterion status'
        criteria.add(row['id'])
    findings, lowered = set(), False
    anchors = {}
    proofs = {}
    for f in [f for entry in (known[0] if known else []) for f in entry['findings']] + (known[1] if known else []):
        if ident := f.get('identity'):
            anchors.setdefault(ident['cause_id'], set()).add(registry.cause_key(f))
            if f.get('reproduction'):
                proofs.setdefault((registry.cause_key(f), json.dumps(f['reproduction'], sort_keys=True)), ident['case_id'])
    for row in answer['findings']:
        if isinstance(row, dict):
            identity_present = 'identity' in row or identities
            identity = row.pop('identity', None)
            row.pop('severity', None)  # the program counts it from the score, nobody says it
            row.pop('late', None)
            extra = {k: row.pop(k, None) for k in ('root', 'harm', 'reopens')}  # older reviews do not have them
        if not has_keys(row, 'id criterion_id kind score area case origin base_result title impact reproduction owner_note'):
            return 'invalid finding'
        row.update(extra)
        if identity_present:
            row['identity'] = identity
        if identity is not None:
            if (not has_keys(identity, 'invariant_id component cause_id case_id evidence') or not all(nonempty(v) for v in identity.values())
                    or row['kind'] != 'defect' or row['criterion_id'] is None or row['criterion_id'] not in criteria or identity['invariant_id'] not in (required if required is not None else criteria)):
                return 'cause identity needs an approved criterion, component, cause ID, case ID and mapping evidence'
            cause = registry.cause_key(row)
            if anchors.get(identity['cause_id'], {cause}) != {cause}:
                return 'cause ID maps to a different or ambiguous invariant/component; use null for an unknown mapping'
            anchors.setdefault(identity['cause_id'], set()).add(cause)
            if row.get('reproduction'):
                proof = (cause, json.dumps(row['reproduction'], sort_keys=True))
                if proofs.get(proof, identity['case_id']) != identity['case_id']:
                    return 'the same reproduction must keep its case ID'
                proofs[proof] = identity['case_id']
        if extra['harm'] not in (None, *registry.HARMS) or any(extra[k] is not None and not nonempty(extra[k]) for k in ('root', 'reopens')):
            return 'harm is leak, loss, regression or null; root and reopens are text or null'
        if not all(nonempty(row[k]) for k in ('id', 'title', 'impact')) or row['id'] in findings:
            return 'missing or duplicate finding'
        criterion = row['criterion_id']
        if criterion is not None and (not isinstance(criterion, str) or criterion not in criteria):
            return 'finding points to an unknown criterion'
        if any(row[k] is not None and not nonempty(row[k]) for k in ('base_result', 'owner_note')):
            return 'base_result and owner_note are text or null'
        if row['kind'] == 'defect':
            score = row['score']
            if type(score) is not int or not 1 <= score <= 10:
                return 'defect needs a score from 1 to 10'
            if row['area'] not in AREAS or row['case'] not in CASES:
                return 'defect needs an area and where its case comes from'
            if row['harm']:  # confirmed harm is serious whatever the score says
                row['score'] = score = min(score, PASS - 1)
            if row['case'] == 'constructed' and 2 < score < PASS and not row['harm']:  # no ordinary use: not worth a whole review to say again
                row['score'] = score = PASS
                lowered = True
            row['severity'] = 'critical' if score < PASS else 'major' if score < 8 else 'minor'
            if not has_keys(row['reproduction'], 'steps expected actual') or not all(
                nonempty(row['reproduction'][k]) for k in row['reproduction']
            ):
                return 'defect needs a reproduction'
            if row['origin'] not in ORIGINS:
                return 'defect needs an origin'
            if row['severity'] == 'critical' and row['base_result'] is None:
                return 'critical defect needs its result on the base version'
        elif row['kind'] != 'suggestion' or any(
            row[k] is not None for k in ('score', 'area', 'case', 'origin', 'base_result', 'reproduction', 'owner_note')
        ):
            return 'invalid suggestion'
        else:
            row['severity'] = None
        findings.add(row['id'])
    if known:
        lowered = registry.settle(answer, *known) or lowered
    blocking = blockers(answer)
    if lowered and not blocking and answer['verdict'] == 'reject':
        answer['verdict'] = 'accept'
    if bool(blocking) != (answer['verdict'] == 'reject'):
        return ('reject requires a critical defect that the change introduced or exposed, '
                'or that fails a criterion; such a defect requires reject')
    spared = [row for row in answer['findings'] if row['severity'] == 'critical' and row not in blocking]
    if any(row['owner_note'] is None for row in spared):
        return 'a critical defect that does not return the work needs an owner_note'
    if answer['verdict'] == 'accept' and any(row['origin'] == 'unknown' and not row.get('late') for row in spared):
        return 'a critical defect of unknown origin requires undecided'
    return criteria_error(answer, required)


def blockers(answer):
    """Critical defects the author has to repair. Records without an origin are older than the field and block."""
    failed = {row['id'] for row in answer['criteria'] if row['status'] == 'failed'}
    return [finding for finding in answer['findings'] if finding['severity'] == 'critical' and not finding.get('late')
            and (finding.get('origin') in (None, 'introduced', 'exposed') or finding['criterion_id'] in failed)]


def marks(answer):
    """For the owner: the worst score of each area. No finding is 10, unless a criterion of the task is not met."""
    met = bool(answer['criteria']) and all(row['status'] == 'met' for row in answer['criteria'])
    looked = answer['verdict'] != 'undecided'
    worst = {area: min((f['score'] for f in answer['findings'] if f.get('area') == area), default=None) for area in AREAS}
    return 'Оценки: ' + ', '.join(
        f"{name} {worst[area] if worst[area] is not None else 10 if looked and (area != 'spec' or met) else 'без оценки'}"
        for area, name in AREAS.items()) + '.'


def describe(findings):
    blocks = []
    for finding in findings:
        text = f"{finding['id']} {finding['title']}\nImpact: {finding['impact']}"
        if finding.get('score'):
            text += f"\nScore: {finding['score']} of 10, area {finding['area']}, case {finding['case']}"
        if (case := finding['reproduction']) is not None:
            text += f"\nRun: {case['steps']}\nExpected: {case['expected']}\nActual: {case['actual']}"
        if finding.get('origin'):
            text += f"\nOrigin: {finding['origin']}"
        if finding.get('base_result'):
            text += f"\nOn the base version: {finding['base_result']}"
        blocks.append(text)
    return '\n\n'.join(blocks)


def record(run, answer, version, invocation, number):
    entry = {**answer, 'version': version, 'round': number, 'run': invocation}
    write_rows(run / 'reviews.jsonl', [*history(run), entry])
    return entry


def finding_key(finding):
    return finding['id'], finding['criterion_id'], finding['title']


def deferred(reviews):
    entries = {}
    for entry in reviews:
        blocking = blockers(entry)
        for finding in entry['findings']:
            if finding not in blocking:
                entries[finding_key(finding)] = entry, finding
                continue
            # The criterion may change when a defect turns out to block after all.
            for key in [k for k, (_, old) in entries.items() if k[0] == finding['id']
                        and (k[2] == finding['title'] or old['severity'] == 'critical')]:
                del entries[key]
        # A defect of unknown origin is checked again in every review: silence means it is gone.
        for key in [k for k, (at, old) in entries.items() if at is not entry and unclear({'findings': [old]})]:
            del entries[key]
    return entries


def spared(reviews):
    """Critical defects that did not return the work: the owner has to hear of them.
    A reviewer keeps the ID of an open finding, so the last critical word about it counts."""
    return list({finding['id']: finding for _, finding in deferred(reviews).values()
                 if finding['severity'] == 'critical'}.values())


def unclear(answer):
    """Critical defects nobody could call old or new."""
    return [finding for finding in answer['findings'] if finding['severity'] == 'critical' and not finding.get('late')
            and finding.get('origin') == 'unknown']


def journal(run, *, include_blockers=False):
    """Keep distinct findings even if a later reviewer reuses a local ID."""
    reviews = history(run)
    if not reviews:
        return
    entries = deferred(reviews)
    if include_blockers:
        entry = reviews[-1]
        for finding in blockers(entry):
            entries[finding_key(finding)] = entry, finding
    write_rows(run / 'remarks.jsonl', (
        {**finding, 'round': entry['round'], 'version': entry['version']}
        for entry, finding in entries.values()
    ))


def write_rows(path, entries):
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, encoding='utf-8', delete=False) as stream:
        for entry in entries:
            stream.write(json.dumps(entry, ensure_ascii=False) + '\n')
        stream.flush()
        os.fsync(stream.fileno())
        temp = stream.name
    os.replace(temp, path)
