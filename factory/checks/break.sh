#!/bin/bash
# break.sh PREFIX : tries to lose or spoil the record. Each case in parallel, about half a minute.
. "$(dirname "$0")/../place.sh"; export SHPT_CHECKS=1 QUIET=1; C=$F/checks; p=$1; PY="python3 $F/step.py"; export MSB_HOME=$H/msb; M=msb
S() { python3 $F/step.py $1 $2 "do it" --plan $C/plans/$3.json; }
vm() { $M ls | grep "shpt-$1-" | grep -c running; }
waitcall() { for i in $(seq 60); do python3 $F/journal_read.py runs/$1/*-$2 2>/dev/null | grep -q "$3 None" && return; sleep .3; done; echo "  never saw the call"; }
gone() { for i in $(seq 40); do [ "$(vm $1)" = 0 ] && { echo "  sandbox gone in ~$((i/2))s"; return; }; sleep .5; done; echo "  SANDBOX STILL RUNNING"; }
live() { $PY ${p}live coder x --plan $C/plans/slow-coder.json >/dev/null & waitcall ${p}live coder Bash; echo "live: while working, the record says"; python3 $F/journal_read.py runs/${p}live/*-coder; kill $!; }
kill_all() { $PY ${p}ka coder x --plan $C/plans/slow-coder.json >/dev/null 2>&1 & P=$!; waitcall ${p}ka coder Bash; echo "kill -9 of the whole factory"; J=$(pgrep -P $P); V=$(pgrep -P $J); kill -9 $P $J $V 2>/dev/null; gone ${p}ka
  S ${p}ka coder coder-good >/dev/null; S ${p}ka coder coder-good >/dev/null; grep '"lost"' runs/${p}ka/journal.jsonl; echo "  reported $(grep -c '"lost"' runs/${p}ka/journal.jsonl) time(s)"; }
kill_rec() { $PY ${p}kr acceptor x --plan $C/plans/slow-acceptor.json > /tmp/${p}kr & P=$!; waitcall ${p}kr acceptor run; echo "kill -9 of the recorder alone"; kill -9 $(pgrep -P $P); gone ${p}kr; wait $P; echo "  $(cut -c1-200 /tmp/${p}kr) $(python3 $F/journal_read.py runs/${p}kr/*-acceptor | head -1)"; }
kill_step() { $PY ${p}ks coder x --plan $C/plans/slow-coder.json >/dev/null 2>&1 & P=$!; waitcall ${p}ks coder Bash; echo "kill -9 of the step alone"; kill -9 $P; gone ${p}ks; S ${p}ks coder coder-good >/dev/null; grep '"lost"' runs/${p}ks/journal.jsonl; echo "  dead sandboxes left: $($M ls | grep -c "shpt-${p}ks-"), folders left: $(ls /private/tmp | grep -c "shpt-${p}ks-")"; }
no_write() { $PY ${p}nw coder x --plan $C/plans/slow-coder.json > /tmp/${p}nw & P=$!; waitcall ${p}nw coder Bash; echo "recording forbidden midway"; chmod 400 runs/${p}nw/*-coder/events.jsonl; s=$(date +%s); wait $P; echo "  after $(($(date +%s)-s))s: $(cut -c1-300 /tmp/${p}nw)"; gone ${p}nw; chmod 600 runs/${p}nw/*-coder/events.jsonl; }
no_start() { echo "a secret it cannot hide:"; SHPT_TEST_SECRET=short $PY ${p}ns architect x --plan $C/plans/architect.json | cut -c1-200; echo "  sandboxes: $(vm ${p}ns)"
  $PY ${p}ro architect x --plan $C/plans/architect.json >/dev/null; chmod 500 runs/${p}ro; echo "nowhere to record:"; $PY ${p}ro architect x --plan $C/plans/architect.json 2>&1 | tail -1 | cut -c1-160; chmod 700 runs/${p}ro; echo "  runs in total: $(ls -d runs/${p}ro/*-architect | wc -l) (one was before)"; }
leak() { export SHPT_TEST_SECRET=SHPTsecretVALUE0123456789; echo "secret in words / in a file"; S ${p}l1 coder leak-say | cut -c1-300; S ${p}l2 coder leak-file | cut -c1-300; echo "  found in records: $(grep -rl $SHPT_TEST_SECRET runs/${p}l1 runs/${p}l2 | wc -l)"; }
for c in live kill_all kill_rec kill_step no_write no_start leak; do $c > /tmp/$p.$c 2>&1 & done; wait
for c in live kill_all kill_rec kill_step no_write no_start leak; do echo "== $c"; cat /tmp/$p.$c; done
