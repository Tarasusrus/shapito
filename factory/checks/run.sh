#!/bin/bash
# run.sh [quick] : tries to break everything the factory promises, on scripted models in real sandboxes. No real model is called.
# quick = without sandboxes. Exit 0 only if every line is as it must be. Two lines of work at a time: more only makes them slower.
C=$(cd "$(dirname "$0")" && pwd); F=$(dirname "$C"); p=c$(date +%H%M%S); t=$(mktemp -d /private/tmp/shpt.XXXXXX); export QUIET=1 SHPT_CHECKS=1
one(){ n=$1; shift; "$@" > $t/$n 2>&1; echo $? > $t/$n.rc; }
# its own home: the runs of the checks do not mix with real ones and go away with it
R=${SHAPITO_HOME:-$HOME/.shapito/factory}; export SHAPITO_HOME=$t/home; mkdir -p $t/home/bin; for x in msb sandbox; do ln -s "$R/$x" $t/home/$x; done; echo '[]' > $t/home/claude-limits.json
for x in dagu msb recorder libkrunfw.5.dylib; do ln -s "$R/bin/$x" "$SHAPITO_HOME/bin/$x"; done
(cd "$F/../shapito" && go build -o "$SHAPITO_HOME/bin/shapito" .) || exit 1
D=$t/dags; python3 "$F/place.py" "$D"; python3 "$F/place.py"
a(){ one process dagu test "$D"; one process-broken bash "$C/mutate.sh"; one rules python3 "$C/test_rules.py"; one review python3 "$C/test_review.py"; one tongue python3 "$C/test_tongue.py"; [ -n "$q" ] || { one roles python3 "$C/roles_check.py" ${p}r; one breach python3 "$C/breach.py" ${p}b; one old bash "$C/old_scen.sh" ${p}o; one killed bash "$C/project_scen.sh" ${p}k "killed stuck silent heavier limits"; }; }
b(){ for x in Rules Conversation BadAnswers "Check Words"; do one "talk-${x% *}" python3 "$C/test_talk.py" $x & done; wait; one talk2 python3 "$C/test_changes.py"; [ -n "$q" ] || { one receipts bash "$C/receipts_check.sh" ${p}x; one instruments bash "$C/instruments_check.sh" ${p}i; one door bash "$C/door_scen.sh" ${p}d; one spec bash "$C/spec_scen.sh" ${p}s "whole forms empty"; one part bash "$C/part_scen.sh" ${p}q "whole asks"; one part-hard bash "$C/part_scen.sh" ${p}u "stops back"; one part-odd bash "$C/part_scen.sh" ${p}v odd; one part-old bash "$C/part_scen.sh" ${p}w old; one spec-odd bash "$C/spec_scen.sh" ${p}t "forge odd many"; one project bash "$C/project_scen.sh" ${p}p "taken back left red against two login"; one paths bash "$C/all.sh" ${p}a; }; }
q=$1; a & b & wait; bad=0
for f in $t/*.rc; do n=$(basename $f .rc); [ $(cat $f) = 0 ] && echo "ok    $n" || { bad=1; echo "BAD   $n"; tail -15 $t/$n | cut -c1-300; }; done
[ $bad = 0 ] && rm -r $t || echo "all output: $t"; exit $bad
