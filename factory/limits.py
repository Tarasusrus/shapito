#!/usr/bin/env python3
"""How much of the Codex subscription is used. Asks the program itself (app-server); spends no tokens. Prints one JSON line."""
import json, os, subprocess, sys, threading, place
def codex(home):
    p = subprocess.Popen([os.environ.get('SHPT_CODEX_BIN', 'codex'), 'app-server'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env={**os.environ, 'CODEX_HOME': home})
    w = threading.Timer(20, p.kill); w.start()
    def ask(i, m, q):
        p.stdin.write(json.dumps({'id': i, 'method': m, 'params': q}) + '\n'); p.stdin.flush()
        for l in p.stdout:
            d = json.loads(l)
            if d.get('id') == i and 'method' not in d:
                if 'result' not in d: raise RuntimeError(d.get('error'))
                return d['result']
        raise RuntimeError('no answer')
    try:
        ask(1, 'initialize', {'clientInfo': {'name': 'factory', 'version': '0'}}); p.stdin.write('{"method":"initialized"}\n')
        r = ask(2, 'account/rateLimits/read', None)['rateLimits']
        return [{'used': x['usedPercent'], 'window_min': x['windowDurationMins'], 'resets_at': x['resetsAt']} for x in (r['primary'], r['secondary']) if x]
    finally: w.cancel(); p.kill()
if __name__ == '__main__': print(json.dumps(codex(str(place.CODEX))))
