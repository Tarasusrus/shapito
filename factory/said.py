#!/usr/bin/env python3
"""Before the rounds: if the owner sent the work back, their words become the verdict and the notes for the author. Prints how many times that has happened."""
import json, os, pathlib, subprocess, sys, place, review
R = place.RUNS / sys.argv[1]; raw = os.environ.get('DAG_PUSHBACK', '')
J = R / 'journal.jsonl'; count = lambda: print(sum('"event": "returned"' in l for l in open(J)) if J.exists() else 0)
if not raw: count(); sys.exit()
p = json.loads(raw); this = f"{p.get('iteration')} {p.get('at')}"; seen = R / 'heard-return'
if seen.exists() and seen.read_text() == this: count(); sys.exit()  # a later step of the same process is told of it again
why = (p.get('inputs') or {}).get('why', '').strip()
if not why: sys.exit('the owner gave no reason')
head = subprocess.run(['git', '-C', R / 'project', 'rev-parse', 'HEAD'], capture_output=True, text=True, check=True).stdout.strip()
(R / 'verdict').write_text(json.dumps({'verdict': 'reject', 'version': head})); (R / 'notes').write_text('The owner sent the work back, their words are above.')
with open(R / 'owner-said.md', 'a') as f: f.write('- ' + why + '\n')
with open(R / 'journal.jsonl', 'a') as f: f.write(json.dumps({'role': 'owner', 'event': 'returned', 'version': head[:7], 'why': why}, ensure_ascii=False) + '\n')
if review.exhausted(R):
    (R / 'owner-review-hold').write_text(why)
[f.unlink() for f in R.glob('made-*')]; seen.write_text(this); count()
