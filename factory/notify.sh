#!/bin/bash
# Dagu calls this when a run starts waiting for a person. The words go as arguments, never as script text.
# It rings only for a work somebody said yes to, or to the requirements it was cut from: Dagu does not hand our QUIET on, so a check must be known by what it lacks. A file `quiet` in the home silences all.
. "$(dirname "$0")/place.sh"; r=runs/$DAG_RUN_ID; ring=; [ -z "$QUIET" ] && [ ! -e quiet ] && grep -qsE '"(approved|spec)":' "$r/order.json" && ! ls "$r"/plans-* > /dev/null 2>&1 && ring=1
echo "$(date +%T) $DAG_NAME $DAG_RUN_ID $* ${ring:+(rang)}" >> notified.log
[ -z "$ring" ] || osascript -e 'on run a' -e 'display notification (item 1 of a) with title "Shapito" sound name "Glass"' -e 'end run' "$1"
