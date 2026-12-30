#!/bin/bash
. "$(dirname "$0")/place.sh"; cd "runs/$1" || { echo none; exit; }
[ -f question.md ] && { echo question; exit; }
if [ "${2:-}" = code ]; then
    # a round that was cut off is not over: it counts as a reject
    s=$(PYTHONPATH="$F" python3 -c 'from pathlib import Path; import review; R = Path.cwd(); print("limit" if review.exhausted(R) else "stuck" if review.stuck(R) else "reject" if review.pending(R) else "")')
    [ -n "$s" ] && { echo "$s"; exit; }
fi
python3 -c 'import json; print(json.load(open("verdict"))["verdict"])' 2>/dev/null || echo none
