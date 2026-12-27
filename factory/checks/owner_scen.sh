#!/bin/bash
# owner_scen.sh ID DAG "coder plans" : the owner sends the work back once, then takes it. Needs `dagu start-all`.
. "$(dirname "$0")/../place.sh"; export SHPT_CHECKS=1 QUIET=1; C=$F/checks; id=$1; d=$2; $C/scen.sh $id $d "$3" acceptor-accept | grep -E '==|verdict'
waits(){ grep -c " $id The work is ready" notified.log; }
dagu human-task push-back $d -r $id --step owner --input why=OWNER-WORDS-42 > /tmp/$id.pb 2>&1; echo "$id push rc $?"
for i in $(seq 45); do [ $(waits) -ge 2 ] && break; sleep 1; done
echo "$id asked $(waits) times; briefs with the words: $(cat runs/$id/*-coder/brief.md | grep -c OWNER-WORDS-42); delivered before yes: $(ls runs/$id/delivered 2>/dev/null | wc -l)"
dagu human-task complete $d -r $id --step owner > /tmp/$id.ok 2>&1; echo "$id complete rc $?"
for i in $(seq 20); do [ -d runs/$id/delivered ] && break; sleep 1; done; echo "$id delivered: $(ls runs/$id/delivered | tr '\n' ' ')"; grep -h '"owner"' runs/$id/journal.jsonl
