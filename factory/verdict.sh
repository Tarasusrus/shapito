#!/bin/bash
. "$(dirname "$0")/place.sh"; cd "runs/$1" || { echo none; exit; }
[ -f question.md ] && { echo question; exit; }
if [ "${2:-}" = code ]; then
    PYTHONPATH="$F" python3 -c 'from pathlib import Path; import review; raise SystemExit(not review.exhausted(Path.cwd()))' && { echo limit; exit; }
fi
python3 -c 'import json; print(json.load(open("verdict"))["verdict"])' 2>/dev/null || echo none
