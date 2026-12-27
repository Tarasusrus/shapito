"""Where everything lies. The code is in the repository; runs, orders, programs and sandboxes are in the home of the factory, never in the repository."""
import base64, json, os, pathlib, subprocess, sys, time
F = pathlib.Path(__file__).resolve().parent
H = pathlib.Path(os.environ.get('SHAPITO_HOME') or '~/.shapito/factory').expanduser().resolve()
RUNS, ORDERS, MSB, RECORDER = H / 'runs', H / 'orders', H / 'bin/msb', H / 'bin/recorder'
MSB_ENV = {'MSB_HOME': str(H / 'msb')}
CODEX = pathlib.Path(os.environ.get('SHPT_CODEX_HOME') or '~/.codex-shapito').expanduser()
def find(kind, name):
    """Roles and practices for the checks exist only while the checks run."""
    f = F / kind / name
    return F / 'checks' / kind / name if not f.exists() and os.environ.get('SHPT_CHECKS') == '1' else f
def claude_token(): return subprocess.run(['security', 'find-generic-password', '-s', 'shapito-claude', '-w'], capture_output=True, text=True, check=True).stdout.strip()
def codex_login():
    """What the program in the sandbox needs to believe it is logged in, and the real key apart. No e-mail, no name, no signature, no other keys."""
    t = json.load(open(CODEX / 'auth.json'))['tokens']; b = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip('=')
    c = json.loads(base64.urlsafe_b64decode(t['id_token'].split('.')[1] + '==')); k = 'https://api.openai.com/auth'
    who = b({'alg': 'none'}) + '.' + b({'exp': c.get('exp', 0), k: {x: c.get(k, {}).get(x) for x in ('chatgpt_account_id', 'chatgpt_plan_type')}}) + '.' + b('none')
    return {'auth_mode': 'chatgpt', 'OPENAI_API_KEY': None, 'tokens': {'id_token': who, 'access_token': '@TOKEN@', 'refresh_token': 'not-here', 'account_id': t['account_id']}, 'last_refresh': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}, t['access_token']
def dags(to=None):
    """Dagu reads the processes from its own folder: put them there with the real paths."""
    to = pathlib.Path(to or H / 'dagu/dags'); to.mkdir(parents=True, exist_ok=True)
    for d in F.glob('dags/*.yaml'):
        t = d.read_text().replace('@FACTORY@', str(F)).replace('@HOME@', str(H)); o = to / d.name
        if d.name.endswith('.test.yaml') and to == H / 'dagu/dags': continue
        if not o.exists() or o.read_text() != t: tmp = o.with_name(f'.{o.name}.{os.getpid()}'); tmp.write_text(t); tmp.replace(o)
if __name__ == '__main__': dags(*sys.argv[1:])
