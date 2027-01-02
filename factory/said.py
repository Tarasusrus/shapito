#!/usr/bin/env python3
"""Before the rounds: if the owner sent the work back, their words become the verdict and the notes for the author. Prints how many times that has happened."""
import json, os, pathlib, subprocess, sys, place, review
R = place.RUNS / sys.argv[1]; raw = os.environ.get('DAG_PUSHBACK', '')
J = R / 'journal.jsonl'; E = review.journal_of(R); count = lambda more=0: print(sum(e['event'] == 'returned' for e in E) + more)
if not raw: count(); sys.exit()
p = json.loads(raw); this = f"{p.get('iteration')} {p.get('at')}"; seen = R / 'heard-return'
if seen.exists() and seen.read_text() == this or any(e.get('push') == this for e in E): count(); sys.exit()  # a later step of the same process is told of it again
why = (p.get('inputs') or {}).get('why', '').strip()
if not why: sys.exit('the owner gave no reason')
head = subprocess.run(['git', '-C', R / 'project', 'rev-parse', 'HEAD'], capture_output=True, text=True, check=True).stdout.strip()
review.returned(R, why, head, push=this)
seen.write_text(this); count(1)
