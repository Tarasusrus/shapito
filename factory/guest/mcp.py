import sys, json, subprocess, os, re
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"  # what the agent runs must not leave compiled files in the project: they void the tests receipt
allowed = sys.argv[1].split(',') if sys.argv[1] else []
try: STAGE = json.load(open(os.environ.get('SHPT_JOB', '/job/job.json')))['stage_sec']  # how long one run of the tests may take
except (OSError, KeyError, ValueError): STAGE = 300
S = lambda *n: {'type': 'object', 'properties': {x: {'type': 'string'} for x in n}, 'required': list(n)}
T = {'read_file': ('Read a file', S('path')), 'write_file': ('Write a file', S('path', 'content')), 'run': ('Run a shell command', S('command')), 'stage': ('Run an instrument by its name on the project as it is now; gives a receipt', S('name'))}
def sh(c, **k): return subprocess.run(c, stdin=subprocess.DEVNULL, capture_output=True, text=True, **k)  # our own input is the channel of requests: a search without a path would wait on it and eat the next one
def call(n, a):
    if n not in allowed: return f'tool {n} is not granted', True
    try:
        if n == 'read_file': return open(a['path']).read(), False
        if n == 'write_file': os.makedirs(os.path.dirname(a['path']) or '.', exist_ok=True); open(a['path'], 'w').write(a['content']); return 'ok', False
        if n == 'stage':
            p = sh(['stage', a['name']], timeout=STAGE + 30); t = p.stdout; return t + p.stderr, not re.search(r'\nexit 0\nreceipt [^\n]+\n\Z', t)
        p = sh(a['command'], shell=True, timeout=100)
        return f'exit {p.returncode}\n{p.stdout}{p.stderr}', p.returncode != 0
    except Exception as e: return str(e), True
for l in sys.stdin:
    m = json.loads(l)
    if 'id' not in m: continue
    k = m['method']
    if k == 'initialize': r = {'protocolVersion': m['params']['protocolVersion'], 'capabilities': {'tools': {}}, 'serverInfo': {'name': 'bench', 'version': '1'}}
    elif k == 'tools/list': r = {'tools': [{'name': n, 'description': T[n][0], 'inputSchema': T[n][1]} for n in allowed]}
    elif k == 'tools/call':
        t, e = call(m['params']['name'], m['params'].get('arguments') or {}); r = {'content': [{'type': 'text', 'text': t}], 'isError': e}
    else: r = {}
    print(json.dumps({'jsonrpc': '2.0', 'id': m['id'], 'result': r}), flush=True)
