"""How much effort a work deserves. The price of a mistake is settled in the talk: it is the path of the
order, and for requirements, which are built part by part later, its field `stakes`. The table says what
that buys: how many reviews, how deep each program thinks, and which roles get another model than their
own. A work keeps the row it began with: a new table does not change it, and a return does not raise it."""
import json
import time

import place

DEPTHS = ('low', 'medium', 'high', 'xhigh', 'max')  # what both programs know
DEEP = DEPTHS[2:]
CLAUDE = ('claude-fable-5-2', 'claude-opus-5-6', 'claude-sonnet-5-6', 'claude-haiku-5-5')
KEYS = {'reviews', 'claude', 'codex', 'models'}
BUDGETS = {'minutes', 'mtokens'}  # may be left out: review.py has the usual ones


def known(program):
    """The models of the vendor of this program and how deep each can think. The one who checks must not be of
    the one who wrote, so nothing else is taken."""
    if program == 'claude':
        return {model: DEPTHS for model in CLAUDE}
    models = json.loads((place.F / 'guest/catalog.json').read_text())['models']
    return {m['slug']: [x['effort'] for x in m['supported_reasoning_levels'] if x['effort'] in DEPTHS] for m in models}


def table():
    rows = json.loads((place.F / 'effort.json').read_text())
    if set(rows) != {'light', 'normal', 'strict'}:
        raise ValueError(f'effort.json: unknown or missing levels: {sorted(rows)}')
    for level, row in rows.items():
        if not KEYS <= set(row) <= KEYS | BUDGETS or any(type(row[k]) is not int or row[k] < 1 for k in BUDGETS & set(row)) or type(row['reviews']) is not int or row['reviews'] < 1 or type(row['models']) is not dict:
            raise ValueError(f'effort.json: {level} needs {sorted(KEYS)}, reviews from 1, models by role')
        if not {row['claude'], row['codex']} <= set(DEPTHS):
            raise ValueError(f'effort.json: {level} needs a depth for each program, one of {DEPTHS}')
        for role in row['models']:
            path = place.find('roles', f'{role}.json')
            if not path.exists():
                raise ValueError(f'effort.json: {level} names an unknown role: {role}')
            kit = json.loads(path.read_text())
            if kit['program'] == 'command':
                raise ValueError(f'effort.json: {level} gives a model to {role}, which has none')
            pick(row, role, kit)
    return rows


def pick(row, role, kit):
    """The model and the depth for one role of a work. A work from before the levels, or from before they
    named models, runs as it did."""
    program, row = kit['program'], row or {}
    if program == 'command':
        return kit['model'], None
    model, depth = row.get('models', {}).get(role, kit['model']), row.get(program)
    if (depths := known(program).get(model)) is None:
        raise ValueError(f'effort.json: {role} works in {program}, which has no model {model}')
    if depth not in (None, *depths):
        raise ValueError(f'effort.json: {model} cannot think at {depth}')
    return model, depth


def level(order):
    return order.get('stakes') if order['path'] == 'spec' else order['path']


def of(run):
    """The row a work began with. None: an order without a level, from before there were any."""
    try:
        return json.loads((run / 'effort.json').read_text())
    except FileNotFoundError:
        return None


def write(run, row, why):
    with open(run / 'journal.jsonl', 'a') as journal:
        journal.write(json.dumps({'at': round(time.time(), 2), 'role': 'shapito', 'event': 'effort', **row, 'why': why},
                                 ensure_ascii=False) + '\n')
    (run / 'effort.json').write_text(json.dumps(row))


def settle(run, order):
    if (name := level(order)) in table():  # a part or a task gets the row of the work above it
        write(run, {'level': name, **table()[name]}, f"{order['if_wrong']} {order['why']}")


def inherit(above, run):
    """A part and a task are worth what the whole work is worth."""
    if (row := of(above)) and not of(run):
        write(run, row, f'as {above.name}')
