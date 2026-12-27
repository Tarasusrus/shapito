#!/bin/bash
# last.sh RUN ROLE : how the last try of that role ended. Not the last event of the run: a stopped check must not hide a finished coder.
. "$(dirname "$0")/place.sh"; python3 - "$1" "$2" <<'P'
import json, sys
o = 'none'
for l in open(f'runs/{sys.argv[1]}/journal.jsonl'):
    e = json.loads(l)
    if e['role'] == sys.argv[2] and e['event'] in ('start', 'end'): o = e.get('outcome', 'started')
print(o)
P
