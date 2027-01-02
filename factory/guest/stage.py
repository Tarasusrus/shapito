# Runs as root next to the agent. The agent may only ask for a stage by name; the stage itself, its number and the record are not in its hands.
import json, os, secrets, socket, subprocess, sys, tempfile, time
def tree():
    # what exactly the project looks like now, without touching the index used for the result
    i = tempfile.mktemp(dir='/root'); g = ['git', '-c', 'safe.directory=*', '-c', 'core.hooksPath=/dev/null', '--git-dir=/root/base.git', '--work-tree=/work']; e = {**os.environ, 'GIT_INDEX_FILE': i}
    subprocess.run([*g, 'add', '-A'], env=e, capture_output=True)
    for d in json.load(open('/job/job.json')).get('delivers', []):  # handed over even if the project ignores it, so it counts here too
        if os.path.exists('/work/' + d): subprocess.run([*g, 'add', '-f', d], env=e, capture_output=True)
    t = subprocess.run([*g, 'write-tree'], env=e, capture_output=True, text=True).stdout.strip(); os.path.exists(i) and os.remove(i); return t
def serve(stages):
    s = socket.socket(socket.AF_UNIX); s.bind('/run/stage.sock'); os.chmod('/run/stage.sock', 0o666); s.listen(4)
    while True:
        c, _ = s.accept()
        try:
            c.settimeout(5); name = c.recv(100).decode(errors='replace').strip()
            if name not in stages: c.sendall(f'no such stage. There are: {", ".join(stages)}\n'.encode()); continue
            before = tree(); t0 = time.time(); p = subprocess.run(['sh', '-c', stages[name]], cwd='/work', user=1500, group=1500, extra_groups=[], env={'HOME': '/home/agent', 'PATH': os.environ['PATH'], 'PYTHONDONTWRITEBYTECODE': '1'}, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace', timeout=json.load(open('/job/job.json')).get('stage_sec', 300))
            after = tree(); n = secrets.token_hex(8)
            with open('/out/receipts.jsonl', 'a') as f: f.write(json.dumps({'stage': name, 'receipt': n, 'rc': p.returncode, 'tree': before if before == after else None, 'sec': round(time.time() - t0, 1)}) + '\n'); f.flush(); os.fsync(f.fileno())
            c.settimeout(20); c.sendall(f'{p.stdout[-6000:]}\nexit {p.returncode}\nreceipt {name}: {n}\n'.encode())
        except subprocess.TimeoutExpired as e:
            with open('/out/timeouts.jsonl', 'a') as f: f.write(json.dumps({'stage': name, 'sec': e.timeout}) + '\n')
            try: c.sendall(f'the stage broke: {e}\n'.encode())
            except OSError: pass
        except Exception as e:
            try: c.sendall(f'the stage broke: {e}\n'.encode())
            except OSError: pass
        finally: c.close()
if __name__ == '__main__':
    c = socket.socket(socket.AF_UNIX); c.connect('/run/stage.sock'); c.sendall(' '.join(sys.argv[1:]).encode() + b'\n')
    while b := c.recv(65536): sys.stdout.write(b.decode(errors='replace'))
