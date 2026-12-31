"""Serve one pinned project map on an authenticated loopback endpoint."""

import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import hmac
import json
from pathlib import Path
import secrets
import sys

from project_map import (diagnostics, go_adapter, inventory, page, python_links, repository,
                         runs)


class MapServer(HTTPServer):
    def __init__(self, checkout, log, go_worker=None):
        self.checkout = checkout
        self.go_worker = go_worker
        self.diagnostics = log
        self.credential = secrets.token_urlsafe(32)
        self.snapshot = None
        super().__init__(('127.0.0.1', 0), MapRequest)
        self.authority = '{}:{}'.format(*self.server_address)
        self.origin = f'http://{self.authority}'

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(5)
        return connection, address

    def handle_error(self, request, client_address):
        print('Ошибка обработки запроса карты.', file=sys.stderr)

    def refresh(self):
        try:
            facts, issues = self.checkout.collect()
        except repository.RepositoryError as error:
            if self.snapshot is not None:
                self.snapshot = dict(self.snapshot, stale=True)
            self.diagnostics.git_failure(error.stage)
            return 503, dict(error=f'Не удалось прочитать данные Git ({error.stage}).',
                             stage=error.stage)
        sources = inventory.sourceInventory(facts)
        shell_paths = {path for _, path, language, _ in sources if language == 'shell'}
        go_results, configuration, go_issues = go_adapter.collect_go_results(
            self.go_worker, facts, shell_paths)
        unavailable = [issue['rawRelativePath'] for issue in issues]
        links = go_adapter.resolve_go_imports(facts, go_results, unavailable, issues=go_issues,
                                              configuration=configuration)
        paths = {fact['rawRelativePath']: fact['relativePath'] for fact in facts}
        issues.extend(go_issues)
        contents = {fact['rawRelativePath']: fact['content'] for fact in facts}
        python_paths = [path for _, path, language, is_test in sources
                        if language == 'python' and not is_test and path in contents]
        python_imports, broken = python_links.resolve_python_imports(
            {path: contents[path] for path in python_paths})
        links = [*links, *python_imports]
        issues.extend(dict(path=paths[path], stage='parse', reason='syntax-error') for path in broken)
        snapshot = inventory.buildSnapshot(facts, sources=sources)
        snapshot.update(
            generation=1 if self.snapshot is None else self.snapshot['generation'] + 1,
            complete=not issues,
            links=[dict(source=paths[source], target=paths[target]) for source, target in links],
            project=self.checkout.root.name,
            lines={path: contents[raw].count(b'\n') for path, raw, _, is_test in sources
                   if not is_test and raw in contents},
            works=runs.project_works(self.checkout.root),
            issues=[{key: issue[key] for key in ('path', 'stage', 'reason')} for issue in issues],
        )
        self.diagnostics.refresh(issue=next(iter(issues), None))
        self.snapshot = snapshot
        return 200, snapshot


class MapRequest(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send(self, status, content, content_type, *, referrer_policy='no-referrer'):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(content)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', referrer_policy)
        self.end_headers()
        self.wfile.write(content)

    def _json(self, status, payload):
        self._send(status, json.dumps(payload).encode('utf-8'), 'application/json')

    def _authorized(self, *, refresh):
        origins = self.headers.get_all('Origin', [])
        valid_origin = origins == [self.server.origin] or (not origins and not refresh)
        credentials = self.headers.get_all('Authorization', [])
        expected = f'Bearer {self.server.credential}'.encode('ascii')
        return (self.headers.get_all('Host') == [self.server.authority] and valid_origin
                and len(credentials) == 1
                and hmac.compare_digest(credentials[0].encode('latin-1'), expected))

    def do_GET(self):
        if self.path == '/' and self.headers.get_all('Host') == [self.server.authority]:
            # Preserve the browser's Origin header on same-origin refresh POSTs.
            self._send(200, page.shell(), 'text/html; charset=utf-8', referrer_policy='same-origin')
        elif (self.path in page.ASSETS
              and self.headers.get_all('Host') == [self.server.authority]):
            self._send(200, (page.WEB / self.path[1:]).read_bytes(),
                       f'{page.ASSETS[self.path]}; charset=utf-8')
        elif self.path.partition('?')[0] != '/api/snapshot':
            self._json(404, {'error': 'Страница не найдена.'})
        elif not self._authorized(refresh=False):
            self._json(403, {'error': 'Доступ запрещён.'})
        elif self.server.snapshot is None:
            self._json(409, {'error': 'Сначала обнови карту.'})
        else:
            self._json(200, self.server.snapshot)

    def do_POST(self):
        if self.path.partition('?')[0] != '/api/refresh':
            self._json(404, {'error': 'Страница не найдена.'})
        elif not self._authorized(refresh=True):
            self._json(403, {'error': 'Доступ запрещён.'})
        else:
            self._json(*self.server.refresh())


def main():
    parser = argparse.ArgumentParser(description='Запустить локальную карту проекта.')
    parser.add_argument('checkout', type=Path)
    parser.add_argument('--diagnostics', type=Path)
    parser.add_argument('--go-worker', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()

    try:
        path = args.diagnostics
        if path is None:
            directory = Path.home() / '.local' / 'state' / 'shapito'
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            path = directory / 'map.jsonl'
        with diagnostics.open_diagnostics(path) as log:
            try:
                with repository.pin_checkout(args.checkout) as checkout:
                    try:
                        server = MapServer(checkout, log, args.go_worker)
                    except OSError:
                        print('Не удалось открыть локальный порт (listen).', file=sys.stderr)
                        return 1
                    with server:
                        print(f'{server.origin}/#{server.credential}', flush=True)
                        server.serve_forever()
            except repository.RepositoryError as error:
                log.git_failure(error.stage)
                print(f'Не удалось открыть рабочую копию Git ({error.stage}).', file=sys.stderr)
                return 1
    except OSError:
        print('Не удалось открыть локальный журнал карты.', file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == '__main__':
    sys.exit(main())
