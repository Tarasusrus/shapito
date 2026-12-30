#!/usr/bin/env python3
"""The tester has looked at the old tests; the coder's work that waited aside is put on top of theirs. If it does not fit, the coder starts again."""
import json, pathlib, subprocess, sys, time, place
R = place.RUNS / sys.argv[1]; P = R / 'project'; w = R / 'waiting.patch'
git = lambda *a: subprocess.run(['git', '-C', str(P), '-c', 'user.name=factory', '-c', 'user.email=factory@local', '-c', 'core.hooksPath=/dev/null', *a], capture_output=True, text=True)
E = [json.loads(l) for l in open(R / 'journal.jsonl')]; told = next((x.get('text', '') for x in reversed(E) if x['role'] == 'coder' and x['event'] == 'end' and x['outcome'] == 'old-tests'), '')
a = git('apply', '--index', str(w)); ok = not a.returncode
if ok: git('commit', '-qm', 'coder')
v = git('rev-parse', 'HEAD').stdout.strip()
if not ok: (R / 'notes').write_text('The tester has changed the old tests. Your earlier work does not fit on top of them, do it again.'); (R / 'verdict').write_text(json.dumps({'verdict': 'reject', 'version': v}))
elif (R / 'verdict').exists(): (R / 'verdict').unlink()
e = {'at': round(time.time(), 2), 'role': 'coder', 'event': 'end', 'outcome': 'done' if ok else 'does-not-fit', 'version': v[:7], 'why': 'joined with the work of the tester', 'text': told}
with open(R / 'journal.jsonl', 'a') as f: f.write(json.dumps(e, ensure_ascii=False) + '\n')
w.unlink(missing_ok=True)
print(e['outcome'])
