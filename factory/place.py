"""Where everything lies. The code is in the repository; runs, orders, programs and sandboxes are in the home of the factory, never in the repository."""
import json, os, pathlib, subprocess, sys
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
def dags(to=None):
    """Dagu reads the processes from its own folder: put them there with the real paths."""
    to = pathlib.Path(to or H / 'dagu/dags'); to.mkdir(parents=True, exist_ok=True)
    for d in F.glob('dags/*.yaml'):
        t = d.read_text().replace('@FACTORY@', str(F)).replace('@HOME@', str(H)); o = to / d.name
        if d.name.endswith('.test.yaml') and to == H / 'dagu/dags': continue
        if not o.exists() or o.read_text() != t: tmp = o.with_name(f'.{o.name}.{os.getpid()}'); tmp.write_text(t); tmp.replace(o)
if __name__ == '__main__': dags(*sys.argv[1:])
