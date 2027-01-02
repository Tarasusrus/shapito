#!/usr/bin/env python3
"""Counts from the journals how the acceptance goes. Reads only: nothing of a run is written or locked.
A task is everything done for one task of a part, all its tries; a part is its own record and the records of its tasks.
What the journals do not say is None, shown as «неизвестно»: unknown is not zero.

metrics.py [--runs DIR] [--work ID] [--until 2027-01-01T18:00] [--units] [--json]"""
import argparse, datetime, json, math, pathlib, re, sys

PHASES = {'implementation': 'реализация', 'testing': 'тестирование', 'review': 'приёмка', 'rework': 'доработки', 'planning': 'планирование'}
REVIEWERS = ('acceptor', 'acceptor-claude')
NAME = re.compile(r'(?P<work>.+?)(?:-s(?P<part>\d+)(?:-t(?P<task>\d+)-(?P<try>\d+))?)?$')


def rows(path):
    try:
        lines = path.read_text(encoding='utf-8', errors='replace').split('\n')  # a text may hold other line ends
    except FileNotFoundError:
        return []
    found = []
    for line in lines:
        try:
            found.append(json.loads(line))
        except ValueError:
            continue  # a line cut off by a crash
    return [row for row in found if isinstance(row, dict)]


def phase(role, repair):
    if role in REVIEWERS:
        return 'review'
    if role == 'coder':
        return 'rework' if repair else 'implementation'
    if role.startswith(('tester', 'check')) and role != 'check-plan':
        return 'testing'
    return 'planning'  # the authors, the reviewers of their documents


def units(runs, until=None):
    """{(kind, name): [(events, reviews, delivered) of each run, the earliest first]}"""
    if not runs.is_dir():
        sys.exit(f'нет папки с прогонами: {runs}')
    found = {}
    for run in sorted(p for p in runs.iterdir() if p.is_dir()):
        events = [e for e in rows(run / 'journal.jsonl') if isinstance(e.get('at'), (int, float))]
        if not events or until and min(e['at'] for e in events) >= until:
            continue
        reviews = rows(run / 'reviews.jsonl')
        if until:  # a run that went on after the line is cut there
            events = [e for e in events if e['at'] < until]
            reviews = reviews[:sum(e.get('role') in REVIEWERS and e.get('event') == 'end' and e.get('outcome') == 'done' for e in events)]
        delivered = not until and (run / 'delivered').exists()  # runs from before «accepted» was written have only this
        record = events, reviews, delivered
        m = NAME.match(run.name)
        if m['task']:
            found.setdefault(('task', f"{m['work']}-s{m['part']}-t{m['task']}"), []).append(record)
            found.setdefault(('part', f"{m['work']}-s{m['part']}"), [])
        else:
            order = next(iter(rows(run / 'order.json')), {}).get('order') or {}
            code = order.get('path') in ('light', 'normal', 'strict', 'task') or any(e.get('role') == 'coder' for e in events)
            kind = 'part' if m['part'] else 'task' if code else None
            if kind:  # requirements and talk are no code: nothing to measure here
                found.setdefault((kind, run.name), []).append(record)
    for records in found.values():
        records.sort(key=lambda r: r[0][0]['at'])  # try 10 comes after try 2
    return found


def measure(kind, name, records, below=()):
    """One unit. `below` are the records of the tasks of a part."""
    every = [*records, *below]
    events = sorted((e for run in every for e in run[0]), key=lambda e: e['at'])
    seconds = dict.fromkeys(PHASES, 0.0)
    tokens, uncounted, untimed, models = {}, 0, 0, set()
    for run, _, _ in every:
        open_ = {}
        for e in run:
            role, event = e.get('role'), e.get('event')
            if event == 'start':
                open_[role] = e
                if e.get('program') not in (None, 'command') and e.get('model'):
                    models.add(e['model'])
            elif event in ('end', 'lost') and role in open_:
                began = open_.pop(role)
                if isinstance(e.get('sec'), (int, float)):
                    seconds[phase(role, began.get('repair'))] += e['sec']
                elif event == 'end':
                    seconds[phase(role, began.get('repair'))] += e['at'] - began['at']
                else:
                    untimed += 1  # «lost» is written when somebody comes back: the wait is no work
                if usage := e.get('usage'):
                    for key in ('in', 'out', 'cached'):
                        if isinstance(usage.get(key), int):
                            tokens[key] = tokens.get(key, 0) + usage[key]
                if began.get('program') not in (None, 'command') and not (usage and usage.get('final', True)):
                    uncounted += 1
    own = [r for run in records for r in run[1]]  # reviews of the unit itself
    judged = sum(e.get('role') in REVIEWERS and e.get('event') == 'end' and e.get('outcome') == 'done' for run in records for e in run[0])
    new = repeated = 0
    for _, reviews, _ in every:  # the numbers of findings are kept within one run only
        seen = set()
        for number, review in enumerate(reviews):
            ids = {f['id'] for f in review.get('findings', []) if f.get('id')}
            if number:
                new += len(ids - seen)
                repeated += len(ids & seen)
            seen |= ids
    mine = [e for run in records for e in run[0]]
    taken = [e['at'] for e in mine if e.get('event') == 'accepted']
    accepted = bool(taken) or any(run[2] for run in records)
    end = max(taken) if taken else events[-1]['at']  # the owner may add a word days after
    level = next((e['level'] for e in reversed(events) if e.get('event') == 'effort' and e.get('level')), None)
    size = next((e['size'] for e in reversed(mine) if e.get('event') == 'accepted' and e.get('size')), None)
    return {
        'kind': kind, 'name': name, 'accepted': accepted,
        'lead_sec': end - events[0]['at'] if accepted else None,
        'seconds': seconds, 'busy_sec': sum(seconds.values()),
        'reviews': max(len(own), judged),
        'first_pass': own[0].get('verdict') == 'accept' if accepted and own else None,
        'escalated': any(e.get('event') in ('review-limit', 'took-against') or e.get('outcome') == 'review-limit' for e in mine),
        'tokens': tokens or None, 'launches_without_count': uncounted, 'launches_without_time': untimed,
        'new_findings': new, 'repeated_findings': repeated,
        'escaped': sum(e.get('event') == 'escaped' for e in events) or None,
        'level': level, 'size': size, 'models': sorted(models),
    }


def collect(runs, work=None, until=None):
    found = units(runs, until)
    result = []
    for (kind, name), records in found.items():
        if work and not (name == work or name.startswith(work + '-')):
            continue
        below = [run for (k, n), runs_ in found.items() if kind == 'part' and k == 'task' and n.startswith(name + '-t') for run in runs_]
        if records or below:
            result.append(measure(kind, name, records, below))
    return result


def percentile(values, p):
    """Nearest rank: always one of the values that were seen."""
    values = sorted(values)
    return values[max(0, math.ceil(p * len(values)) - 1)] if values else None


def share(part, whole):
    return part / whole if whole else None


def summary(found):
    done = [u for u in found if u['accepted']]
    busy = sum(u['busy_sec'] for u in found)
    judged = [u for u in done if u['first_pass'] is not None]
    new, repeated = sum(u['new_findings'] for u in found), sum(u['repeated_findings'] for u in found)
    reviewed = [u['reviews'] for u in found if u['reviews']]
    counted = {key: [u['tokens'][key] for u in found if u['tokens'] and key in u['tokens']] for key in ('in', 'out', 'cached')}
    tokens = {key: sum(values) if values else None for key, values in counted.items()} if any(counted.values()) else None
    escaped = [u['escaped'] for u in found if u['escaped']]
    return {
        'units': len(found), 'accepted': len(done),
        'lead_sec_p50': percentile([u['lead_sec'] for u in done], .5),
        'lead_sec_p95': percentile([u['lead_sec'] for u in done], .95),
        'seconds': {key: sum(u['seconds'][key] for u in found) for key in PHASES},
        'review_ratio': share(sum(u['seconds']['review'] for u in found), busy),
        'review_rounds': share(sum(reviewed), len(reviewed)),
        'first_pass_yield': share(sum(u['first_pass'] for u in judged), len(judged)),
        'new_findings': new, 'repeated_findings': repeated,
        'late_finding_rate': share(new, new + repeated),
        'scope_expansion_rate': None,  # there is no version of the contract yet to compare with
        'escaped_defects': sum(escaped) if escaped else None,  # only what the owner said: silence is no proof
        'escalation_rate': share(sum(u['escalated'] for u in found), len(found)),
        'tokens_per_accepted': {key: None if value is None else value / len(done) for key, value in tokens.items()} if tokens and done else None,
        'busy_sec_per_accepted': share(busy, len(done)),
        'launches_without_count': sum(u['launches_without_count'] for u in found),
        'launches_without_time': sum(u['launches_without_time'] for u in found),
    }


def minutes(sec):
    return 'неизвестно' if sec is None else f'{sec / 60:.0f} мин'


def percent(value):
    return 'неизвестно' if value is None else f'{value:.0%}'


def text(title, s):
    tokens = s['tokens_per_accepted']
    known = lambda key, unit, digits: 'неизвестно' if tokens[key] is None else f'{tokens[key] / unit:.{digits}f}'
    cost = 'неизвестно' if not tokens else f"вход {known('in', 1e6, 2)} млн (из кэша {known('cached', 1e6, 2)}), выход {known('out', 1e3, 0)} тыс."
    if tokens and s['launches_without_count']:
        cost += f"; без счёта запусков: {s['launches_without_count']}, это нижняя граница"
    lost = f" (запусков без известного времени: {s['launches_without_time']})" if s['launches_without_time'] else ''
    return '\n'.join([
        f"{title}: {s['units']}, принято {s['accepted']}",
        f"  Полное время, p50 / p95: {minutes(s['lead_sec_p50'])} / {minutes(s['lead_sec_p95'])}",
        '  Работа агентов: ' + ', '.join(f'{name} {minutes(s["seconds"][key])}' for key, name in PHASES.items()) + lost,
        f"  Доля приёмки: {percent(s['review_ratio'])}",
        f"  Приёмок в среднем: {'неизвестно' if s['review_rounds'] is None else format(s['review_rounds'], '.1f')}",
        f"  Принято с первого раза: {percent(s['first_pass_yield'])}",
        f"  Новые замечания на повторах: {percent(s['late_finding_rate'])} (новых {s['new_findings']}, повторных {s['repeated_findings']}; номера даёт модель, это приближение)",
        f"  Расширение договора: {percent(s['scope_expansion_rate'])}",
        f"  Пропущенные дефекты: {'неизвестно' if s['escaped_defects'] is None else s['escaped_defects']}",
        f"  Не сошлись в пределах приёмок: {percent(s['escalation_rate'])}",
        f"  На одну принятую: {minutes(s['busy_sec_per_accepted'])} работы агентов; токены: {cost}",
    ])


def line(u):
    size = u['size']
    measured = 'размер неизвестен' if not size else f"файлов {size['files']}, +{size['added']}"
    return (f"  {u['name']}  уровень {u['level'] or 'неизвестен'}, {measured}, "
            f"{minutes(u['lead_sec']) if u['accepted'] else 'не принято'}, приёмок {u['reviews']}, модели: {', '.join(u['models']) or 'неизвестны'}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--runs', type=pathlib.Path)
    parser.add_argument('--work')
    parser.add_argument('--until', type=lambda v: datetime.datetime.fromisoformat(v).timestamp())
    parser.add_argument('--units', action='store_true')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    if not args.runs:
        import place
        args.runs = place.RUNS
    found = collect(args.runs, args.work, args.until)
    kinds = {kind: [u for u in found if u['kind'] == kind] for kind in ('task', 'part')}
    if args.json:
        print(json.dumps({kind: {'summary': summary(us), 'units': us} for kind, us in kinds.items()}, ensure_ascii=False))
        return
    for kind, title in (('task', 'Задачи'), ('part', 'Части')):
        print(text(title, summary(kinds[kind])))
        if args.units:
            print('\n'.join(map(line, kinds[kind])))


if __name__ == '__main__':
    sys.exit(main())
