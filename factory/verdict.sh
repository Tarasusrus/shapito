#!/bin/bash
. "$(dirname "$0")/place.sh"; cd "runs/$1" || { echo none; exit; }
[ -f question.md ] && { echo question; exit; }
python3 -c 'import json; print(json.load(open("verdict"))["verdict"])' 2>/dev/null || echo none
