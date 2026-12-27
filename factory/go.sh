#!/bin/bash
# Picks the scripted plan for a role: PLAN_<role> in runs/RUN/plans, one line per call, the last one repeats. No file = real model.
[ -n "$TASK" ] || { echo "empty task" >&2; exit 9; }
. "$(dirname "$0")/place.sh"; f=runs/$1/plans-$2; [ "$FAKE" = 1 ] && export SHPT_CHECKS=1
[ -f $f ] || { [[ $2 = check* ]] || [ "$FAKE" != 1 ]; } || { echo "no plan for $2" >&2; exit 9; }
if [ -f $f ]; then n=$(grep -c "\"role\": \"$2\", \"event\": \"start\"" runs/$1/journal.jsonl 2>/dev/null); p=$(sed -n "$((n+1))p" $f); p=${p:-$(tail -1 $f)}; exec python3 "$F/step.py" $1 $2 "$TASK" --plan "$F/checks/plans/$p.json"; fi
exec python3 "$F/step.py" $1 $2 "$TASK"
