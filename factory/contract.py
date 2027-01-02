"""The acceptance contract: for a criterion in general words, what exactly is judged, agreed before the code.
It is a field of the plan of tasks, so the owner's yes to the plan is their yes to it, and it changes only with a new yes.
Tester, coder and acceptor get the same text with the task."""
import tongue

TEXTS = ('criterion', 'invariant', 'failure', 'promise')  # promise and excluded are for the owner, in their language
LISTS = ('inputs', 'outside', 'verify')


def wrong(contract, mine):
    """What is wrong with the form. `mine` are the criteria of the story."""
    if not isinstance(contract, list):
        return ['contract is a list']
    bad, seen = [], set()
    for row in contract:
        name = str(row.get('criterion')) if isinstance(row, dict) else '?'
        if not (isinstance(row, dict) and all(isinstance(row.get(k), str) and row[k].strip() for k in TEXTS)
                and all(isinstance(row.get(k), list) and all(isinstance(i, str) and i.strip() for i in row[k]) for k in LISTS)
                and row['inputs']):
            bad.append(f'contract {name}: criterion, invariant, failure and promise are texts, inputs, outside and verify are lists, inputs is not empty')
            continue
        if not isinstance(row.get('excluded'), str) or row['outside'] and not row['excluded'].strip():
            bad.append(f'contract {name}: excluded tells the owner what is outside, empty only if outside is empty')
        if name not in mine:
            bad.append(f'contract {name}: it is no criterion of this story')
        if name in seen:
            bad.append(f'contract {name}: written twice')
        seen.add(name)
        if not tongue.english(' '.join([row['invariant'], row['failure'], *row['inputs'], *row['outside']])):
            bad.append(f'contract {name}: all but promise is for the agents, write it in English')
    return bad


def text(contract, ids, now, later=()):
    """The rows for these criteria as an agent gets them. `now` and `later` are the `do` of the checks that exist
    by this task and of those a later task brings; a way of checking that is neither is not run by anything."""
    found = []
    for row in contract:
        if row['criterion'] not in ids:
            continue
        verify = [v if v in now else f'{v} (not run yet: a later task brings it)' if v in later
                  else f'{v} (NOT CHECKED: no check of the plan runs it)' for v in row['verify']]
        found.append('\n'.join([
            f"{row['criterion']}: {row['invariant']}",
            '  Judged inputs: ' + '; '.join(row['inputs']),
            '  Outside the contract: ' + ('; '.join(row['outside']) or 'nothing named'),
            '  When it cannot be done: ' + row['failure'],
            '  Checked by: ' + ('; '.join(verify) or 'NOT CHECKED'),
        ]))
    return '\n'.join(found)


def for_owner(contract, checks):
    """What the owner says yes to: the promise, what it leaves out and what nothing checks."""
    said = []
    for row in contract:
        missing = sum(v not in checks for v in row['verify'])
        line = f"- {row['criterion']}: {row['promise']}"
        if row['excluded'].strip():
            line += f"\n  Не входит: {row['excluded']}"
        if not row['verify']:
            line += '\n  Ничем отдельно не проверяется.'
        elif missing:
            line += f"\n  Способов проверки без самой проверки в плане: {missing} из {len(row['verify'])}."
        said.append('\n' + line)
    return ''.join(said)
