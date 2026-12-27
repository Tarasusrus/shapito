#!/bin/bash
# Dagu calls this when a run starts waiting for a person. The words go as arguments, never as script text.
. "$(dirname "$0")/place.sh"; echo "$(date +%T) $DAG_NAME $DAG_RUN_ID $*" >> notified.log
[ -n "$QUIET" ] || osascript -e 'on run a' -e 'display notification (item 1 of a) with title "Shapito" sound name "Glass"' -e 'end run' "$1"
