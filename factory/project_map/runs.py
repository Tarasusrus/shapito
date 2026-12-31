"""Read the recorded works of one project: which agents ran, in what order, for how long and at what cost."""

from collections import defaultdict
from itertools import islice
import json
import os
from pathlib import Path
import re

import journal_read


_PART = re.compile(r'(?:-s(\d+))?(?:-t(\d+)-\d+)?$')
_KEPT = 8
_SAID = 300
LATER = ('accepted', 'took-against', 'return-cause', 'escaped', 'escaped-harm')  # the owner answers when they like: that is not the time of the work
KINDS = ('cached', 'cache_written', 'reasoning')  # None: the program did not say


def runs_folder():
    home = os.environ.get('SHAPITO_HOME') or '~/.shapito/factory'
    return Path(home).expanduser() / 'runs'


def _events(journal):
    for line in journal.read_text(errors='replace').splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            yield event


def _tokens(usage):
    usage = usage or {}
    return dict(input=usage.get('in') or 0, output=usage.get('out') or 0,
                **{kind: usage.get(kind) for kind in KINDS})


def _spent(folder, session, event):
    """The tokens of one end. A journal from before the kinds were kept is completed from the record of the run."""
    usage = event.get('usage') or {}
    if usage.get('final') and not usage.keys() & set(KINDS):
        try:
            usage = {**journal_read.spent(folder / session['run'])['usage'], **usage}
        except (OSError, AttributeError, KeyError, TypeError, ValueError):
            pass  # the record is gone or damaged: the kinds stay unknown
    return _tokens(usage)


def read_journal(journal):
    """Return the sessions of one journal and the times of all its events."""
    sessions, times = [], []
    active, by_run = {}, {}
    for event in _events(journal):
        role = event.get('role')
        if 'at' in event and event.get('event') not in LATER:
            times.append(event['at'])
        if event.get('event') == 'start':
            item = dict(at=event['at'], run=event.get('run'), role=role, agent=event.get('program') != 'command',
                        model=event.get('model') or '', outcome='no-end', seconds=None, **_tokens(None))
            sessions.append(item)
            active[role] = by_run[event.get('run')] = item
        elif event.get('event') == 'lost' and event.get('run') in by_run:
            item = by_run[event['run']]
            item.update(outcome='lost', **_tokens(event.get('usage')))
            if active.get(item['role']) is item:
                del active[item['role']]
        elif event.get('event') == 'end' and role in active:
            active[role]['outcome'] = event.get('outcome') or ''
            if 'sec' in event or 'usage' in event:
                # A later end without a measure tells about the step, not about this session.
                item = active.pop(role)
                item.update(seconds=event.get('sec'), **_spent(journal.parent, item, event))
    return sessions, times


def _said(folder):
    try:
        order = json.loads((folder / 'order.json').read_text())
        said = str(order.get('say') or '')
        return said if len(said) <= _SAID else said[:_SAID].rsplit(' ', 1)[0] + '…'
    except (OSError, ValueError, AttributeError):
        return ''


def read_work(runs, name):
    """Join the journals of a work, its parts and their tasks into steps in the order of time."""
    steps = {}
    for folder in sorted([runs / name, *runs.glob(f'{name}-*')]):
        journal = folder / 'journal.jsonl'
        if not journal.is_file():
            continue
        sessions, times = read_journal(journal)
        part, task = _PART.search(folder.name).groups()
        step = steps.setdefault((part, task), dict(part=part, task=task, say='', sessions=[], times=[]))
        step['say'] = _said(folder) or step['say']
        step['sessions'] += sessions
        step['times'] += times
    times = [at for step in steps.values() for at in step.pop('times')]
    ordered = sorted((step for step in steps.values() if step['sessions']),
                     key=lambda step: min(item['at'] for item in step['sessions']))
    for step in ordered:
        step['sessions'].sort(key=lambda item: item['at'])
    return dict(name=name, say=_said(runs / name), steps=ordered,
                began=min(times, default=0), elapsed=round(max(times) - min(times)) if times else 0)


def _work_or_none(runs, name):
    try:
        work = read_work(runs, name)
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        return None
    return work if work['steps'] else None


def _worked_until(journal):
    """Not the time of the file: a word of the owner about an old work does not make it a new one."""
    return max((event['at'] for event in _events(journal) if 'at' in event and event.get('event') not in LATER), default=0)


def project_works(project, runs=None):
    """Return the latest works on this project, the newest first."""
    runs = runs or runs_folder()
    names = defaultdict(float)
    for path in runs.glob('*/project-path'):
        try:
            if path.read_text().strip() == str(project):
                base = _PART.sub('', path.parent.name)
                names[base] = max(names[base], _worked_until(path.parent / 'journal.jsonl'))
        except (OSError, TypeError, UnicodeDecodeError):
            continue
    latest = (_work_or_none(runs, name) for name in sorted(names, key=names.get, reverse=True))
    return list(islice(filter(None, latest), _KEPT))
