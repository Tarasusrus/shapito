"""Where everything lies. The code is in the repository; runs, orders, programs and sandboxes are in the home of the factory, never in the repository."""
import base64, json, os, pathlib, re, subprocess, sys, time
F = pathlib.Path(__file__).resolve().parent
H = pathlib.Path(os.environ.get('SHAPITO_HOME') or '~/.shapito/factory').expanduser().resolve()
RUNS, ORDERS, MSB, RECORDER = H / 'runs', H / 'orders', H / 'bin/msb', H / 'bin/recorder'
MSB_ENV = {'MSB_HOME': str(H / 'msb')}
def version():
    """Which factory this is: an installed one lies in a folder named after its release, a checkout says it by git. Nothing if neither does."""
    if not (F.parent / '.git').exists(): return F.parent.name if re.match(r'v\d', F.parent.name) else ''
    return subprocess.run(['git', '-C', F, 'describe', '--tags', '--always', '--dirty'], capture_output=True, text=True).stdout.strip()
def archive_passports(project, *args):
    """Run the document worker for one project copy, before handing it onward."""
    if not os.path.lexists(project / '.sdd'):
        tracked = subprocess.run(['git', 'ls-files', '--', '.sdd/journal.jsonl'], cwd=project,
                                 capture_output=True, text=True)
        if tracked.returncode:
            return tracked
        if tracked.stdout:
            return subprocess.CompletedProcess([], 1, '', 'The tracked passport journal is missing.\n')
        return subprocess.CompletedProcess([], 0, '', '')
    return subprocess.run([H / 'bin/shapito', 'archivist', *args], cwd=project,
                          capture_output=True, text=True)

def passport_scopes(run, path):
    scopes = [run]
    if path in ('story', 'task') and '-s' in run:
        scopes.append(run.rsplit('-s', 1)[0])
    if path == 'task':
        scopes.append(re.sub(r'-t\d+-\d+$', '', run))
    return tuple(dict.fromkeys(scopes))

def sandbox():
    """What every sandbox starts from: made once by setup.sh."""
    return ['--from-snapshot', (H / 'sandbox').read_text().strip(), '-e', 'PATH=/usr/local/go/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin']
CODEX = pathlib.Path(os.environ.get('SHPT_CODEX_HOME') or '~/.codex-shapito').expanduser()
def find(kind, name):
    """Roles and practices for the checks exist only while the checks run."""
    f = F / kind / name
    return F / 'checks' / kind / name if not f.exists() and os.environ.get('SHPT_CHECKS') == '1' else f
# for the checks of the factory itself: an order names the check of its project
PY = """find . -name 'test_*.py' -not -path '*/node_modules/*' -not -path '*/.*' | sort > /tmp/tests.$$; n=0; while IFS= read -r t; do echo "== $t"; (cd "$(dirname "$t")" && python3 "$(basename "$t")" < /dev/null) || exit 1; n=$((n+1)); done < /tmp/tests.$$; [ $n -gt 0 ] || { echo "no tests: nothing shows that it works"; exit 5; }"""
TESTS = re.compile(r'(^|/)(test_[^/]*|tests?[.](py|[cm]?[jt]sx?)|conftest[.]py|[^/]*(_test|[.]test|[.]spec)[.][^/]+)$|(^|/)(tests?|__tests__|testdata)/')
def hits(f, rule):
    """A rule about files is the beginning of a path, or @tests: whatever the project calls tests."""
    return bool(TESTS.search(f)) if rule == '@tests' else f.startswith(rule)
def claude_token(): return subprocess.run(['security', 'find-generic-password', '-s', 'shapito-claude', '-w'], capture_output=True, text=True, check=True).stdout.strip()
def logged_in(who):
    return (CODEX / 'auth.json').exists() if who == 'codex' else subprocess.run(['security', 'find-generic-password', '-s', 'shapito-claude'], capture_output=True).returncode == 0
def codex_login():
    """What the program in the sandbox needs to believe it is logged in, and the real key apart. No e-mail, no name, no signature, no other keys."""
    t = json.load(open(CODEX / 'auth.json'))['tokens']; b = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip('=')
    c = json.loads(base64.urlsafe_b64decode(t['id_token'].split('.')[1] + '==')); k = 'https://api.openai.com/auth'
    who = b({'alg': 'none'}) + '.' + b({'exp': c.get('exp', 0), k: {x: c.get(k, {}).get(x) for x in ('chatgpt_account_id', 'chatgpt_plan_type')}}) + '.' + b('none')
    return {'auth_mode': 'chatgpt', 'OPENAI_API_KEY': None, 'tokens': {'id_token': who, 'access_token': '@TOKEN@', 'refresh_token': 'not-here', 'account_id': t['account_id']}, 'last_refresh': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}, t['access_token']
def state(run, dag):
    p = subprocess.run(['dagu', 'status', f'--run-id={run}', dag], capture_output=True, text=True); m = re.search(r'(?m)^([A-Za-z][A-Za-z _]*?) - \d{4}-', p.stdout); return m.group(1).lower() if m else 'unknown'
def dags(to=None):
    """Dagu reads the processes from its own folder: put them there with the real paths."""
    to = pathlib.Path(to or H / 'dagu/dags'); to.mkdir(parents=True, exist_ok=True)
    for d in F.glob('dags/*.yaml'):
        t = d.read_text().replace('@FACTORY@', str(F)).replace('@HOME@', str(H)); o = to / d.name
        if d.name.endswith('.test.yaml') and to == H / 'dagu/dags': continue
        if to != H / 'dagu/dags': t = re.sub(r'(?m)^queue:.*\n', '', t)  # `dagu test` cannot read a queue named after the run
        if not o.exists() or o.read_text() != t: tmp = o.with_name(f'.{o.name}.{os.getpid()}'); tmp.write_text(t); tmp.replace(o)
if __name__ == '__main__': dags(*sys.argv[1:])
