"""Write one offline HTML page: the map of a checkout and one recorded work on it."""
import argparse
import logging
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from map_server import MapServer
from project_map import diagnostics, page, repository, runs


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


def recorded_work(run):
    run = run.resolve()
    if not (run / 'journal.jsonl').is_file():
        raise SystemExit(f'No journal in {run}, check the path of the run.')
    return runs.read_work(run.parent, run.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('checkout', type=Path)
    parser.add_argument('run', type=Path)
    parser.add_argument('worker', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    work = recorded_work(args.run)
    with TemporaryDirectory() as tmp:
        snapshot = project_snapshot(args.checkout, args.worker.resolve(), Path(tmp) / 'map.jsonl')
    revision = describe_revision(args.checkout)
    snapshot.update(works=[work], revision=revision)
    args.output.write_text(page.report(snapshot))
    logging.info('Rendered %s at %s with %d links, %d steps and %d analysis issues', args.output,
                 revision, len(snapshot['links']), len(work['steps']), len(snapshot['issues']))


if __name__ == '__main__':
    main()
