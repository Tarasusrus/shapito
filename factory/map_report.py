"""Write one offline HTML page: the folder map of a checkout and the sessions of one recorded run."""
import argparse
from collections import Counter
from datetime import datetime
import json
import logging
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from map_server import MapServer
from project_map import diagnostics, repository


REPORT = Path(__file__).resolve().parent / 'project_map' / 'report'


def project_snapshot(checkout, worker, log_path):
    with diagnostics.open_diagnostics(log_path) as log:
        with repository.pin_checkout(checkout) as project:
            with MapServer(project, log, worker) as server:
                status, snapshot = server.refresh()
                if status != 200:
                    raise RuntimeError(snapshot['error'])
                return snapshot


def describe_revision(checkout):
    def git(*command):
        return subprocess.check_output(['git', '-C', str(checkout), *command], text=True).strip()
    changed = git('status', '--porcelain', '--untracked-files=no')
    return git('rev-parse', '--short', 'HEAD') + (' с правками' if changed else '')


def group_sources(snapshot):
    groups = {}
    for folder in snapshot['folders']:
        for item in folder['modules']:
            path = item['relativePath']
            parts = path.split('/')
            key = '/'.join(parts[:2]) if parts[0] == 'shapito' and len(parts) > 2 else folder['label']
            groups.setdefault(key, []).append(item)
    return groups


def language_counts(groups):
    return Counter(module['language'] for modules in groups.values() for module in modules)


def group_links(links, groups):
    owner = {item['relativePath']: name for name, items in groups.items() for item in items}
    result = Counter()
    for link in links:
        source, target = owner.get(link['source']), owner.get(link['target'])
        if source and target and source != target:
            result[source, target] += 1
    return [dict(source=source, target=target, value=count)
            for (source, target), count in sorted(result.items())]


def recorded_bytes(path):
    return sum(item.stat().st_size for item in path.rglob('*')
               if not item.is_symlink() and item.is_file())


def read_sessions(run):
    if not (run / 'journal.jsonl').is_file():
        raise SystemExit(f'No journal in {run}, check the path of the run.')
    sessions = []
    sequence = []
    for journal in sorted(run.parent.glob(f'{run.name}*/journal.jsonl')):
        name = journal.parent.name
        if name != run.name and not name.startswith(f'{run.name}-'):
            continue
        sequence.extend(read_run_journal(journal, sessions))
    return sorted(sessions, key=lambda item: item['at']), sequence


def read_run_journal(journal, sessions):
    active = {}
    by_run = {}
    timestamps = []
    for line in journal.read_text().splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            logging.warning('Skipped unreadable journal entry in %s', journal.parent.name)
            continue
        if 'at' in event:
            timestamps.append(event['at'])
        role = event.get('role')
        if event.get('event') == 'start':
            item = dict(at=event['at'], role=role, program=event['program'],
                        model=event.get('model') or '', outcome='no-end')
            item['bytes'] = recorded_bytes(journal.parent / event['run'])
            if item['program'] != 'command':
                sessions.append(item)
            active[role] = by_run[event['run']] = item
        if event.get('event') == 'lost' and event.get('run') in by_run:
            by_run[event['run']].update(outcome='lost', usage=event.get('usage'))
        if (event.get('event') == 'end' and role in active
                and ('sec' in event or 'usage' in event)):
            item = active.pop(role)
            item.update(outcome=event.get('outcome', ''), seconds=event.get('sec'),
                        usage=event.get('usage'))
    return timestamps


def input_tokens(sessions):
    return sum((session.get('usage') or {}).get('in', 0) for session in sessions)


def output_tokens(sessions):
    return sum((session.get('usage') or {}).get('out', 0) for session in sessions)


def recorded_seconds(sessions):
    return round(sum(session.get('seconds') or 0 for session in sessions))


def distinct_roles(sessions):
    return len({session['role'] for session in sessions})


def session_artifact_bytes(sessions):
    return sum(session['bytes'] for session in sessions)


def total_elapsed(timestamps):
    return round(max(timestamps) - min(timestamps)) if timestamps else None


def measured_session_totals(sessions, timestamps):
    return dict(work=recorded_seconds(sessions), elapsed=total_elapsed(timestamps),
                input=input_tokens(sessions), output=output_tokens(sessions),
                bytes=session_artifact_bytes(sessions), sessions=len(sessions),
                roles=distinct_roles(sessions),
                tokenCoverage=sum(bool((item.get('usage') or {}).get('final')) for item in sessions),
                secondsCoverage=sum(item.get('seconds') is not None for item in sessions))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('checkout', type=Path)
    parser.add_argument('run', type=Path)
    parser.add_argument('worker', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    with TemporaryDirectory() as tmp:
        snapshot = project_snapshot(args.checkout, args.worker.resolve(), Path(tmp) / 'map.jsonl')
    groups = group_sources(snapshot)
    sessions, timestamps = read_sessions(args.run)
    revision = describe_revision(args.checkout)
    data = dict(project=args.checkout.resolve().name, revision=revision, generated=datetime.now().astimezone().isoformat(),
                run=args.run.name, groups=groups, links=snapshot['links'],
                groupLinks=group_links(snapshot['links'], groups),
                testCount=snapshot['testCount'], languages=language_counts(groups),
                issues=snapshot['issues'], sessions=sessions,
                totals=measured_session_totals(sessions, timestamps))
    html = (REPORT / 'page.html').read_text()
    bundle = (REPORT / 'echarts.min.js').read_text().replace('</script', '<\\/script')
    data_json = json.dumps(data, ensure_ascii=True).replace('<', '\\u003c')
    args.output.write_text(html.replace('/*ECHARTS*/', bundle).replace('/*SNAPSHOT*/null', data_json))
    logging.info('Rendered %s at %s with %d groups, %d Go links, %d sessions and %d analysis issues',
                 args.output, revision, len(groups), len(snapshot['links']),
                 len(sessions), len(snapshot['issues']))


if __name__ == '__main__':
    main()
