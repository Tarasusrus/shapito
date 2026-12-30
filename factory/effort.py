"""How much effort a work deserves. The price of a mistake is settled in the talk: it is the path of the
order, and for requirements, which are built part by part later, its field `stakes`. The table says what
that buys. A work keeps the row it began with: a new table does not change it."""
import json
import time

import place


def table():
    rows = json.loads((place.F / 'effort.json').read_text())
    if set(rows) != {'light', 'normal', 'strict'}:
        raise ValueError(f'effort.json: unknown or missing levels: {sorted(rows)}')
    for level, row in rows.items():
        if set(row) != {'reviews'} or type(row['reviews']) is not int or row['reviews'] < 1:
            raise ValueError(f'effort.json: {level} needs reviews, a whole number from 1')
    return rows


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
