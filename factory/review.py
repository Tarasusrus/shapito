"""Review history and the limits of a code task, independent of DAG retries."""

import fcntl
import json
import os
import tempfile

ROLES = {'acceptor', 'acceptor-claude'}
MAX_REVIEWS = 3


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


def counts(run):
    reviews = history(run)
    events = list(rows(run / 'journal.jsonl'))
    legacy = sum(e.get('role') in ROLES and e.get('event') == 'end'
                 and e.get('outcome') == 'done' and bool(e.get('version'))
                 and not e.get('review_round') for e in events)
    launches = sum(e.get('role') in ROLES and e.get('event') == 'start' for e in events)
    repairs = sum(e.get('role') == 'coder' and e.get('event') == 'start'
                  and bool(e.get('repair')) for e in events)
    return max(launches, len(reviews) + legacy), repairs


def exhausted(run):
    reviews, repairs = counts(run)
    return reviews >= MAX_REVIEWS or repairs >= MAX_REVIEWS - 1


def lock(run):
    handle = (run / 'review.lock').open('a')
    fcntl.flock(handle, fcntl.LOCK_EX)
    return handle


def has_keys(value, fields):
    return isinstance(value, dict) and value.keys() == set(fields.split())


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def validate(answer):
    """Check relationships the provider schema cannot encode, and validate fallback JSON."""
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
    findings = set()
    for row in answer['findings']:
        if not has_keys(row, 'id criterion_id kind severity title impact reproduction'):
            return 'invalid finding'
        if not all(nonempty(row[k]) for k in ('id', 'title', 'impact')) or row['id'] in findings:
            return 'missing or duplicate finding'
        criterion = row['criterion_id']
        if criterion is not None and (not isinstance(criterion, str) or criterion not in criteria):
            return 'finding points to an unknown criterion'
        if row['kind'] == 'defect':
            if row['severity'] not in ('critical', 'major', 'minor'):
                return 'defect needs a severity'
            if not has_keys(row['reproduction'], 'steps expected actual') or not all(
                nonempty(row['reproduction'][k]) for k in row['reproduction']
            ):
                return 'defect needs a reproduction'
        elif row['kind'] != 'suggestion' or row['severity'] is not None or row['reproduction'] is not None:
            return 'invalid suggestion'
        findings.add(row['id'])
    if bool(blockers(answer)) != (answer['verdict'] == 'reject'):
        return 'reject requires a critical defect, and a critical defect requires reject'
    return ''


def blockers(answer):
    return [finding for finding in answer['findings'] if finding['severity'] == 'critical']


def describe(findings):
    blocks = []
    for finding in findings:
        text = f"{finding['id']} {finding['title']}\nImpact: {finding['impact']}"
        if (case := finding['reproduction']) is not None:
            text += f"\nRun: {case['steps']}\nExpected: {case['expected']}\nActual: {case['actual']}"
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
        for finding in entry['findings']:
            key = finding_key(finding)
            if finding['severity'] != 'critical':
                entries[key] = entry, finding
            else:
                entries.pop(key, None)
    return entries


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
