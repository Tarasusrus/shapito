#!/usr/bin/env python3
"""Before the rounds: if the owner sent the work back, their words become the verdict and the notes for the author. Prints how many times that has happened."""
import json, os, pathlib, subprocess, sys, time, place, review
R = place.RUNS / sys.argv[1]; raw = os.environ.get('DAG_PUSHBACK', '')
J = R / 'journal.jsonl'; E = review.journal_of(R); count = lambda more=0: print(sum(e['event'] == 'returned' for e in E) + more)
if not raw: count(); sys.exit()
p = json.loads(raw); this = f"{p.get('iteration')} {p.get('at')}"; seen = R / 'heard-return'
if seen.exists() and seen.read_text() == this or any(e.get('push') == this for e in E): count(); sys.exit()  # a later step of the same process is told of it again
why = (p.get('inputs') or {}).get('why', '').strip()
if not why: sys.exit('the owner gave no reason')
head = subprocess.run(['git', '-C', R / 'project', 'rev-parse', 'HEAD'], capture_output=True, text=True, check=True).stdout.strip()
(R / 'verdict').write_text(json.dumps({'verdict': 'reject', 'version': head})); 
last = review.history(R)[-1:]; still = review.describe(review.blockers(last[0])) if last else ''  # the owner may only say "repair what was found"
(R / 'notes').write_text('The owner sent the work back, their words are above.' + (f'\n\nWhat the last review found, still open unless the owner says otherwise:\n\n{still}' if still else ''))
with open(R / 'owner-said.md', 'a') as f: f.write('- ' + why + '\n')
[(R / f).unlink(missing_ok=True) for f in ('owner-decides', 'set-aside')]; [f.unlink() for f in R.glob('made-*')]
reviews, repairs = review.counts(R)
more = {'review_caps': {'reviews': reviews + 1, 'repairs': repairs + 1}} if review.exhausted(R) else {}  # at the limit their words buy one repair and one review
with open(J, 'a') as f: f.write(json.dumps({'at': round(time.time(), 2), 'role': 'owner', 'event': 'returned', 'push': this, 'version': head[:7], 'why': why, **more}, ensure_ascii=False) + '\n')  # last: whoever finds this line finds everything above done
seen.write_text(this); count(1)
