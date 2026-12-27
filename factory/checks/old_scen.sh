#!/bin/bash
# old_scen.sh PREFIX : an old test contradicts the task. The tester is called and decides; a vague claim is refused; if the tester keeps the test, the code goes back
. "$(dirname "$0")/../place.sh"; export SHPT_CHECKS=1 QUIET=1; C=$F/checks; 
one(){ id=$1; mkdir -p runs/$id; printf '%s\n' $3 > runs/$id/plans-coder; echo $4 > runs/$id/plans-tester-old; echo acceptor-accept > runs/$id/plans-acceptor; echo architect > runs/$id/plans-planner
 dagu start --run-id=$id $2 -- RUN=$id BASE=project-old > runs/$id.log 2>&1
 { echo "== $id $2 [$3 / $4] verdict $($F/verdict.sh $id)"; python3 -c "
import json
for l in open('runs/$id/journal.jsonl'):
    e=json.loads(l)
    if e['event']=='end': print('  ',e['role'],e['outcome'],e.get('why','')[:90].replace(chr(10),' '))"; } > /tmp/$id.out; }
one $1a path-light coder-old tester-fixes & one $1b path-normal coder-old tester-fixes & wait; one $1c path-light coder-old-vague tester-fixes & one $1d path-light coder-old tester-keeps & wait; cat /tmp/$1[abcd].out
v(){ [ "$($F/verdict.sh $1)" = $2 ] || { echo "WRONG $1: must be $2"; bad=1; }; }
v ${1}a accept; v ${1}b accept; v ${1}c reject; v ${1}d reject; exit ${bad:-0}
