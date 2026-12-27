#!/bin/bash
# scen.sh ID DAG "coder plans" "acceptor plans"
. "$(dirname "$0")/../place.sh"; export SHPT_CHECKS=1 QUIET=1; C=$F/checks; mkdir -p runs/$1
echo tester > runs/$1/plans-tester; echo architect > runs/$1/plans-architect; echo architect > runs/$1/plans-planner; printf '%s\n' $3 > runs/$1/plans-coder; printf '%s\n' $4 > runs/$1/plans-acceptor
s=$(date +%s); dagu start --run-id=$1 $2 -- RUN=$1 > runs/$1.log 2>&1; echo "== $1 $2 start rc $? $(($(date +%s)-s))s: $(dagu status --run-id=$1 $2 2>&1 | grep -iE 'status' | head -1)"
python3 -c "
import json
for l in open('runs/$1/journal.jsonl'):
    e=json.loads(l)
    if e['event']=='end': print('  ',e['role'],e['outcome'],e.get('version',''),e.get('why','')[-90:].replace(chr(10),' '))"
echo "  verdict $(cat runs/$1/verdict) delivered: $(ls runs/$1/delivered 2>/dev/null | tr '\n' ' ')"
