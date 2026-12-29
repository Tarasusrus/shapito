"""Run with python3 factory/project_map_browser_trial.py on the Mac.

Open both printed URLs in Chrome and click Send POST on each page.
Keep the two Origin lines and the final result as evidence.
"""

from contextlib import ExitStack
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from queue import Empty, Queue
from threading import Thread


class TrialPage(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != '/page':
            self.send_error(404)
            return
        action = escape(self.server.destination, quote=True)
        body = (
            '<!doctype html><title>Project map Origin trial</title>'
            f'<form method="post" action="{action}">'
            '<button>Send POST</button></form>'
        ).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.server.received.put((self.path, self.headers.get_all('Origin')))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *_args):
        pass


def main():
    received = Queue()
    with ExitStack() as resources:
        receiver, source = (
            resources.enter_context(HTTPServer(('127.0.0.1', 0), TrialPage))
            for _ in range(2)
        )
        receiver_origin = f'http://127.0.0.1:{receiver.server_port}'
        source_origin = f'http://127.0.0.1:{source.server_port}'
        receiver.destination = '/refresh?trial=same#client-only'
        source.destination = f'{receiver_origin}/refresh?trial=foreign'
        # Only observations at the destination count as evidence.
        receiver.received = received
        source.received = Queue()
        for server in (receiver, source):
            thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05})
            thread.start()
            resources.callback(thread.join)
            resources.callback(server.shutdown)

        print(f'Open in Chrome and click Send POST on each page:\n'
              f'{receiver_origin}/page\n{source_origin}/page', flush=True)
        expected = {
            '/refresh?trial=same': [receiver_origin],
            '/refresh?trial=foreign': [source_origin],
        }
        for _ in range(len(expected)):
            try:
                path, origins = received.get(timeout=120)
            except Empty:
                raise SystemExit('FAIL: timed out waiting for Chrome POST') from None
            print(f'{path} Origin={origins!r}', flush=True)
            if path not in expected or expected.pop(path) != origins:
                raise SystemExit('FAIL: unexpected request target or Origin')
        print('PASS: both POSTs carried the sending page origin')


if __name__ == '__main__':
    main()
