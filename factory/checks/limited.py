"""limited.py OUT SECONDS PROGRAM... : runs one set of checks into the file OUT and its exit code into OUT.rc, but no longer than SECONDS.
A set that takes longer is stopped with all it has started, and OUT.slow says so. The same happens when somebody stops the checks."""
import os, pathlib, re, signal, subprocess, sys, time
out, limit, cmd = sys.argv[1], float(sys.argv[2]), sys.argv[3:]
marks = [x for x in cmd if re.fullmatch(r'c\d{6}[a-z]', x)]  # the names of its runs begin with this: sandboxes and Dagu carry it
def belongs(root):
    """Everything the set has started. Some of it leaves the family, that is known by the name of the run."""
    rows = [l.split(None, 2) for l in subprocess.run(['ps', '-axo', 'pid=,ppid=,command='], capture_output=True, text=True).stdout.splitlines()]
    found = {root} - {None}
    while more := {int(r[0]) for r in rows if int(r[1]) in found} - found: found |= more
    return (found | {int(r[0]) for r in rows if len(r) > 2 and any(m in r[2] for m in marks)}) - {os.getpid()}
def stop(p):
    for _ in range(20):  # again: what dies last may have started something
        for pid in (left := belongs(p.pid if p and p.poll() is None else None)):
            try: os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError): pass
        if not left: return
        time.sleep(.2)
def on_signal(what):
    for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP): signal.signal(s, what)
def leave(*_): raise SystemExit(130)
rc, p = 130, None; on_signal(leave)
try:
    with open(out, 'w') as f: p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
    rc = p.wait(limit)
except subprocess.TimeoutExpired: rc = 124; pathlib.Path(out + '.slow').write_text(f'{limit / 60:g}')
finally:
    on_signal(signal.SIG_IGN)  # an impatient second Ctrl-C must not leave half of it alive
    if rc in (124, 130): stop(p)
    pathlib.Path(out + '.rc').write_text(f'{rc}\n')
