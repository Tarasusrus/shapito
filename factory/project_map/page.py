"""Put the page together: for the server as it is, for a report as one file with the data inside."""

import json
from pathlib import Path


WEB = Path(__file__).with_name('web')
ASSETS = {'/launch.js': 'text/javascript', '/screens.js': 'text/javascript', '/map.css': 'text/css'}


def shell():
    return (WEB / 'page.html').read_bytes()


def report(snapshot):
    style = f'<style>\n{(WEB / "map.css").read_text()}</style>'
    data = json.dumps(snapshot).replace('<', '\\u003c')
    scripts = f'<script>\n{(WEB / "screens.js").read_text()}</script>\n<script>showReport({data});</script>'
    html = (WEB / 'page.html').read_text()
    for tag, content in (('<link rel="stylesheet" href="/map.css">', style),
                         ('<script src="/screens.js" defer></script>\n', ''),
                         ('<script src="/launch.js" defer></script>', scripts)):
        if html.count(tag) != 1:
            raise RuntimeError(f'The page has changed, the report cannot find {tag}')
        html = html.replace(tag, content)
    return html
