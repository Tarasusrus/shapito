#!/bin/bash
# run.sh [since REF | release | only SET... | all] : tries to break what the factory promises, on scripted models in real sandboxes. No real model is called.
# Alone it runs the fast sets that the change against origin/main concerns, see touched.json, and names the heavy ones it leaves for later.
# release = every set that the changes since the last release concern. Heavy sets go singly: side by side they only wait for each other.
# What has passed is written down for this very version, so a second `release` runs only the rest, and tools/release.sh builds nothing without it.
# only = the named sets, while you work on them. Exit 0 only if every line is as it must be. A set that takes too long is stopped: SLOW is no success.
C=$(cd "$(dirname "$0")" && pwd); F=$(dirname "$C"); p=c$(date +%H%M%S); export QUIET=1 SHPT_CHECKS=1; mode=${1:-since}
version(){ [ -z "$(git -C "$F" status --porcelain)" ] && git -C "$F" rev-parse 'HEAD^{tree}'; }  # nothing if there are edits that no version holds
K=$(version); G=$(git -C "$F" rev-parse --path-format=absolute --git-common-dir)/shapito-checked/$K; HEAVY=" $(python3 -c "import json; print(*json.load(open('$C/touched.json'))['heavy'])") "
case $mode in since) W=$(python3 "$C/touched.py" ${2:+"$2"}) || exit 1;; all) W=all;; only) shift; [ $# -gt 0 ] || { echo "name at least a set"; exit 2; }; W=$(printf '%s\n' "$@");;
 release) [ -n "$K" ] || { echo "commit first: a release is built from a commit"; exit 2; }; W=$(python3 "$C/touched.py" "$(git -C "$F" describe --tags --abbrev=0 HEAD^ 2> /dev/null)") || exit 1;; *) sed -n 2,6p "$0"; exit 2;; esac
passed(){ [ -n "$K" ] && [ "$(version)" = "$K" ] && mkdir -p "$G" && touch "$G/$1"; }
[ -n "$W" ] || { echo "NOTHING WAS CHECKED; run.sh all checks everything"; [ $mode != release ] || passed release; exit; }; t=$(mktemp -d /private/tmp/shpt.XXXXXX)
one(){ n=$1; shift; [ ! -f $t/stop ] || return 0; [ "$W" = all ] || grep -qx -- "$n" <<< "$W" || return 0; case $HEAVY in *" $n "*) h=heavy m=600;; *) h=fast m=240;; esac
 [ $mode$h != sinceheavy ] || { [ $now = heavy ] || echo $n >> $t/later; return 0; }; [ $now = $h ] || return 0
 [ $mode = release ] && [ -f "$G/$n" ] && { touch $t/$n.before; return 0; }; echo lost > $t/$n.rc; python3 "$C/limited.py" $t/$n $m "$@"; }
# its own home: the runs of the checks do not mix with real ones and go away with it
R=${SHAPITO_HOME:-$HOME/.shapito/factory}; export SHAPITO_HOME=$t/home; mkdir -p $t/home/bin; for x in msb sandbox; do ln -s "$R/$x" $t/home/$x; done; echo '[]' > $t/home/claude-limits.json
for x in dagu msb libkrunfw.5.dylib; do ln -s "$R/bin/$x" "$SHAPITO_HOME/bin/$x"; done
(cd "$F/../shapito" && go build -o "$SHAPITO_HOME/bin/shapito" . && go build -o "$SHAPITO_HOME/bin/recorder" ./recorder) || exit 1
D=$t/dags; python3 "$F/place.py" "$D"; python3 "$F/place.py"
a(){ one choice python3 "$C/test_touched.py"; one go bash -c 'cd "$0/../shapito" && go vet ./... && go test ./...' "$F"; one map bash -c 'cd "$0" && python3 -m unittest $(ls test_*map*.py | grep -v "_installed\|_go_manifest_facts")' "$F"; one map-installed bash -c 'cd "$0" && python3 -m unittest $(ls test_*map*.py | grep "_installed\|_go_manifest_facts")' "$F"; one process dagu test "$D"; one process-broken bash "$C/mutate.sh"; one runner python3 "$C/test_run.py"; one rules python3 "$C/test_rules.py"; one review python3 "$C/test_review.py"; one contract python3 "$C/test_contract.py"; one unnamed python3 "$C/test_unnamed.py"; one registry python3 "$C/test_registry.py"; one termination python3 "$C/test_termination.py"; one timing python3 "$C/test_timing.py"; one metrics python3 "$C/test_metrics.py"; one tongue python3 "$C/test_tongue.py"; one roles python3 "$C/roles_check.py" ${p}r; one breach python3 "$C/breach.py" ${p}b; one old bash "$C/old_scen.sh" ${p}o; one killed bash "$C/project_scen.sh" ${p}k "killed stuck silent heavier limits"; }
b(){ for x in Rules Conversation BadAnswers "Check Words"; do one "talk-${x% *}" python3 "$C/test_talk.py" $x & done; wait; one talk2 python3 "$C/test_changes.py"; one receipts bash "$C/receipts_check.sh" ${p}x; one instruments bash "$C/instruments_check.sh" ${p}i; one door bash "$C/door_scen.sh" ${p}d; one spec bash "$C/spec_scen.sh" ${p}s "whole forms empty"; one part bash "$C/part_scen.sh" ${p}q "whole simple asks"; one part-hard bash "$C/part_scen.sh" ${p}u "stops back"; one part-odd bash "$C/part_scen.sh" ${p}v odd; one part-old bash "$C/part_scen.sh" ${p}w old; one spec-odd bash "$C/spec_scen.sh" ${p}t "forge odd many"; one project bash "$C/project_scen.sh" ${p}p "taken back left red against two login"; one paths bash "$C/all.sh" ${p}a; }
stopped(){ trap '' INT TERM HUP; touch $t/stop; while [ -n "$(jobs -r)" ]; do pkill -TERM -f "limited.py $t/"; sleep .3; done; echo "STOPPED, all output: $t"; exit 130; }; trap stopped INT TERM HUP
now=fast; a & b & wait; now=heavy; { a; b; } & wait; bad=0; shopt -s nullglob
for f in $t/*.before; do echo "ok    $(basename $f .before), checked before"; done
for f in $t/*.rc; do n=$(basename $f .rc); if [ $(cat $f) = 0 ]; then echo "ok    $n"; passed $n; continue; fi
 bad=1; rm -f "$G/$n" "$G/release"; [ -f $t/$n.slow ] && echo "SLOW  $n: stopped after $(cat $t/$n.slow) min, its last words:" || echo "BAD   $n"; tail -15 $t/$n | cut -c1-300; done
[ $mode != only ] || for n in $W; do [ -f $t/$n.rc ] || { bad=1; echo "BAD   $n: there is no such set"; }; done
[ ! -f $t/later ] || echo "LATER $(xargs < $t/later): heavy, run.sh release runs them before a release"
case $bad$mode in 0release|0all) passed release || { echo "NOT WRITTEN DOWN: the files are not those of a commit"; [ $mode = all ] || bad=1; };; esac
[ $bad = 0 ] && rm -r $t || echo "all output: $t"; exit $bad
