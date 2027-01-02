"""Review history and the limits of a code task, independent of DAG retries."""

import fcntl
import json
import os
import tempfile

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


def exhausted(run):
    reviews, repairs = counts(run)
    most, most_repairs = caps(run)
    # A repair still gets the check and the review it was made for.
    return reviews >= most or repairs >= most_repairs and not pending(run)


def lock(run):
    handle = (run / 'review.lock').open('a')
    fcntl.flock(handle, fcntl.LOCK_EX)
    return handle


def has_keys(value, fields):
    return isinstance(value, dict) and value.keys() == set(fields.split())


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def validate(answer, known=None):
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
    for row in answer['findings']:
        if isinstance(row, dict):
            row.pop('severity', None)  # the program counts it from the score, nobody says it
            row.pop('late', None)
            extra = {k: row.pop(k, None) for k in ('root', 'harm', 'reopens')}  # older reviews do not have them
        if not has_keys(row, 'id criterion_id kind score area case origin base_result title impact reproduction owner_note'):
            return 'invalid finding'
        row.update(extra)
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
    return ''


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
