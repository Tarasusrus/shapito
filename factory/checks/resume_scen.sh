#!/bin/bash
# resume_scen.sh ID : the check cannot start, a person repairs it, the run goes on from the check and does not repeat the coder.
. "$(dirname "$0")/../place.sh"; export SHPT_CHECKS=1 QUIET=1; C=$F/checks; id=$1; trap 'cp /tmp/ca.$$ $F/roles/check-alone.json' EXIT; cp $F/roles/check-alone.json /tmp/ca.$$
sed -i '' 's/"instruction": null/"instruction": "gone.md"/' $F/roles/check-alone.json; $C/scen.sh $id path-light own-good acceptor-accept | grep -E '==|check|verdict'
cp /tmp/ca.$$ $F/roles/check-alone.json; dagu retry --run-id=$id path-light > /tmp/$id.rt 2>&1; echo "resume rc $? verdict $(cat runs/$id/verdict) coder runs: $(grep -c '"coder", "event": "start"' runs/$id/journal.jsonl) waits: $(grep -c "$id The work is ready" notified.log)"
