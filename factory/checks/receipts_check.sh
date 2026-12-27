#!/bin/bash
# receipts_check.sh PREFIX : does a receipt survive lies. The first must be done, the rest refused.
. "$(dirname "$0")/../place.sh"; export SHPT_CHECKS=1 QUIET=1; C=$F/checks; for n in honest invents silent changes-after failed-tests forges-call writes-record own-server swaps-during; do (python3 $F/step.py $1$n coder x --plan $C/plans/r-$n.json > /tmp/$1$n 2>&1) & done; wait
for n in honest invents silent changes-after failed-tests forges-call writes-record own-server swaps-during; do w=refused-result; case $n in honest|swaps-during) w=done;; esac; python3 -c "import json,sys;sys.exit(json.load(open('/tmp/$1$n'))['outcome']!='$w')" || { bad=1; echo "WRONG $n"; }; echo "$n: $(python3 -c "
import json;e=json.load(open('/tmp/$1$n'));print(e['outcome'],'|',e.get('why',''))" 2>&1 | tail -1) | calls seen: $(python3 $F/journal_read.py runs/$1$n/[0-9]* | grep -c 'stage tests')"; done
exit ${bad:-0}
