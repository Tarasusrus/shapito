"""The registry of findings that do not return the work: one file in the project, one entry for one root cause.
The program decides what is known or out of bounds, writes the file at delivery and shows it to the next reviewers."""
import hashlib, json, pathlib, re
import papers

HARMS = ('leak', 'loss', 'regression')  # harm the change brought returns the work in any round
PROVEN = {'required': 'confirmed', 'recorded': 'confirmed', 'constructed': 'hypothetical', 'unknown': 'hypothetical', None: 'idea'}
HEAD = ('# Долг по замечаниям\n\nРаботу из-за них не возвращали. Пишет программа. Случай, встретившийся вживую, заводится задачей; '
        'три разных случая одной причины значат, что пора менять подход.\n')
NAMES = {'confirmed': 'Подтверждённые дефекты', 'hypothetical': 'Гипотетические риски', 'idea': 'Будущие доработки'}


class Broken(ValueError):
    pass


def where(project):
    folder = pathlib.Path(papers.folder(project, 'debt')).parent  # by a name nobody has: a file is a taken place to `folder`
    path = project / folder / 'debt.md'
    if path.is_symlink():
        raise Broken(f'{folder}/debt.md is a link')
    return path


def parse(text):
    """A registry nobody can read is not an empty one: it would be written over."""
    try:
        return json.loads(text.split('```json\n', 1)[1].rsplit('\n```', 1)[0])
    except (IndexError, ValueError):
        raise Broken('debt.md cannot be read: put its json block right, or remove the file') from None


def load(project):
    path = where(project)
    return parse(path.read_text()) if path.is_file() else []


def agreed(project, run):
    """Which contract this work is judged by: a changed one opens the old entries again."""
    part = re.sub(r'-t\d+-\d+$', '', run)
    path = project / papers.folder(project, part) / 'tasks.md'
    try:
        contract = json.loads(path.read_text().split('```json\n', 1)[1].rsplit('\n```', 1)[0]).get('contract')
    except (OSError, IndexError, ValueError):
        return ''
    return hashlib.sha256(json.dumps(contract, sort_keys=True).encode()).hexdigest()[:12] if contract else ''


def covered(project, run):
    """The criteria the contract of this work speaks of: outside it nothing of the reviewer's own returns the work."""
    part = re.sub(r'-t\d+-\d+$', '', run)
    path = project / papers.folder(project, part) / 'tasks.md'
    try:
        contract = json.loads(path.read_text().split('```json\n', 1)[1].rsplit('\n```', 1)[0]).get('contract') or []
        return {row['criterion'] for row in contract}
    except (OSError, IndexError, ValueError, KeyError, TypeError):
        return set()


def cause_key(finding):
    """Explicit identities are scoped to an approved invariant and component; labels are display only."""
    identity = finding.get('identity')
    if identity:
        return 'cause:' + json.dumps([identity['invariant_id'], identity['component'], identity['cause_id']], ensure_ascii=False, separators=(',', ':'))
    return None if 'identity' in finding else finding.get('root') or None


def case_key(finding):
    identity = finding.get('identity')
    return identity['case_id'] if identity else None if 'identity' in finding else finding['id']


def confirmed(finding):
    return PROVEN.get(finding.get('case')) == 'confirmed'


def same(entry, finding):
    if 'identity' in finding or 'identity' in entry:
        cause = cause_key(finding)
        return cause is not None and cause == cause_key(entry)
    if finding.get('root') and entry['root']:
        return finding['root'] == entry['root']
    return finding['title'] == entry['title']


def entry_of(entries, finding):
    """An explicit identity cannot reopen a different cause; ambiguity never merges modern entries."""
    return next((e for e in entries if e['n'] == finding.get('reopens') and
                 ('identity' not in finding and 'identity' not in e or same(e, finding))), None) or next((e for e in entries if same(e, finding)), None)


def settle(answer, previous, debt, contract, agreed_for=()):
    """Marks the serious findings that may not return the work: already in the registry with nothing new, or a scenario
    of the reviewer's own that shows up only after the first round. Confirmed harm is never marked."""
    returned = [f for entry in previous for f in entry['findings'] if f['severity'] == 'critical' and not f.get('late')]
    ids, roots = {f['id'] for f in returned}, {cause_key(f) for f in returned if cause_key(f)}
    marked = False
    for f in answer['findings']:
        if f['severity'] != 'critical' or f.get('harm'):
            continue
        known = entry_of(debt, f)
        if f['criterion_id'] in agreed_for and PROVEN[f['case']] == 'hypothetical':
            f['late'] = 'outside the agreed contract'
        # A case the task names is what this work had to do, whatever was left before.
        elif known and ('identity' not in f or case_of('', f) in known.get('cases', ())) and f['case'] != 'required' and f.get('reopens') != known['n'] and known['contract'] == contract and f['score'] >= known['score']:
            f['late'] = f"already in the registry as {known['n']}"
        elif previous and f['id'] not in ids and cause_key(f) not in roots and PROVEN[f['case']] == 'hypothetical':
            f['late'] = 'a new scenario after the first round that the task does not name'
        else:
            continue
        f['owner_note'] = f['owner_note'] or f['title']
        marked = True
    return marked


def case_of(part, finding):
    if 'identity' in finding:
        return case_key(finding) if confirmed(finding) else None
    return f"{part}:{finding['id']}"


def add(entries, findings, part, contract, left=()):
    """One entry for one cause, however many inputs showed it; it keeps the worst score and any proof.
    `left` are the serious defects of a task that the review of its part checks again: it may still return them."""
    entries = [dict(e) for e in entries]
    for f in findings:
        case = f.get('case') if f['kind'] == 'defect' else None
        steps = f.get('reproduction') or {}
        new = dict(root=f.get('root') or '', title=f['title'], criterion=f['criterion_id'], score=f.get('score') or 10, proven=PROVEN[case],
                   impact=f['impact'], steps=steps.get('steps', ''), expected=steps.get('expected', ''), actual=steps.get('actual', ''),
                   part=part, contract=contract)
        if 'identity' in f: new['identity'] = f['identity']
        case_id = case_of(part, f)
        if f in left:
            new['open'] = True
        old = entry_of(entries, f)
        proof = dict(evidence=f['identity']['evidence'], reproduction=steps, part=part) if f.get('identity') and case_id is not None else None
        if old is None:
            entries.append(dict(n=f'D-{len(entries) + 1}', shown=[f['title']], cases=[case_id] if case_id is not None else [], **new, **({'case_evidence': {case_id: proof}} if proof else {})))
            continue
        if case_id is not None and case_id not in old.get('cases', ()):  # a reviewer may word the same case anew
            old['cases'] = [*old.get('cases', ()), case_id]
            if proof: old['case_evidence'] = {**old.get('case_evidence', {}), case_id: proof}
            old['shown'] = list(dict.fromkeys([*old.get('shown', [old['title']]), f['title']]))
        if new['score'] < old['score'] or old['contract'] != contract or f.get('reopens'):
            old.update({k: v for k, v in new.items() if k not in ('root', 'part', 'proven')}, score=min(new['score'], old['score']))
        if new['proven'] == 'confirmed':
            old['proven'] = 'confirmed'
    return entries


def render(entries):
    text = HEAD
    for kind, name in NAMES.items():
        if found := [e for e in entries if e['proven'] == kind]:
            text += f'\n## {name} ({len(found)})\n\n' + ''.join(
                f"- {e['n']} {e['title']} ({e['part']}). {e['impact']}" + (f" Разных случаев: {len(e['cases'])}, пора менять подход." if cause_key(e) and len(e.get('cases', ())) >= REPEATED else '') + (f" Воспроизвести: {e['steps']}" if e['steps'] else '') + '\n'
                for e in found)
    return text + '\n```json\n' + json.dumps(entries, ensure_ascii=False, indent=1) + '\n```\n'


def closed(debt, run):
    """The entries this review may not bring up again: all but those it is asked to check after the tasks of its own part."""
    return [e for e in debt if not (e.get('open') and e['part'].startswith(run + '-t'))]


REPEATED = 3  # different cases of one cause in the registry


def repeated(entries):
    return '\n'.join(f"- {e['root']}: {'; '.join(e['shown'])}" for e in entries if cause_key(e) and len(e.get('cases', ())) >= REPEATED)


def told(debt):
    """What the next reviewer is told."""
    return '\n'.join(f"{e['n']} (cause: {e['root'] or 'not named'}, identity: {cause_key(e) or 'unmapped'}, cases: {e.get('cases', [])}, score {e['score']}) {e['title']}\n  Run: {e['steps'] or 'nothing to run'}" for e in debt)
