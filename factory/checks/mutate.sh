#!/bin/bash
# Every broken process below must turn the tests red. A line without FAIL means the tests are blind there.
. "$(dirname "$0")/../place.sh"; export SHPT_CHECKS=1 QUIET=1; C=$F/checks; cd "$F"; python3 place.py /tmp/mut-clean.$$; D=/tmp/mut-clean.$$; out=/tmp/mut-out.$$; dagu test $D > /dev/null 2>&1 || { echo "red before any mutation"; exit 1; }
m(){ d=$(mktemp -d /tmp/mutXXXX); cp $D/*.yaml $d; sed -i '' -E "$2" $d/$1; r=$(dagu test $d 2>&1 | grep -E '^(FAIL|ERROR)' | sed "s#$d/##" | head -2 | tr '\n' ';'); cmp -s $d/$1 $D/$1 && r="NOT APPLIED"; echo "${r:-BLIND} <- $1 $2" >> $out; rm -r $d; }
m path-light.yaml 's/depends: \[gate\]/depends: [rounds]/' & m path-normal.yaml 's/limit: 3, interval/limit: 9, interval/' & m path-strict.yaml 's/depends: \[owner\]/depends: [tester]/' &
m round.yaml 's/exit_code: \[5\]/exit_code: [6]/' & m round-light.yaml 's/exit_code: \[4\]/exit_code: [9]/' & m path-normal.yaml '/^  wait:/d' & m path-strict.yaml 's/exit_code: \[3\]/exit_code: [3, 4]/' & m path-strict.yaml '/^  failure:/d' &
m path-spec.yaml 's/depends: \[agreed\]/depends: [goalgate]/' & m path-spec.yaml 's/limit: 2, interval_sec: 1}$/limit: 5, interval_sec: 1}/' & m round-paper.yaml 's/exit_code: \[4\]/exit_code: [9]/' & wait
m path-story.yaml 's/depends: \[begin\]/depends: [taskrounds]/' & m path-story.yaml 's/limit: 2, interval_sec: 1}$/limit: 5, interval_sec: 1}/' & m path-story.yaml 's/exit_code: \[5\]/exit_code: [6]/' & m path-task.yaml 's/depends: \[gate\]/depends: [tester]/' & wait
cat $out; ! grep -q "^BLIND\|^NOT APPLIED" $out; rc=$?; rm -r $D $out; exit $rc
