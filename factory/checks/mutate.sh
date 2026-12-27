#!/bin/bash
# Every broken process below must turn the tests red. A line without FAIL means the tests are blind there.
. "$(dirname "$0")/../place.sh"; export SHPT_CHECKS=1 QUIET=1; C=$F/checks; dagu test dags > /dev/null 2>&1 || { echo "red before any mutation"; exit 1; }
m(){ d=$(mktemp -d /tmp/mutXXXX); cp dags/*.yaml $d; sed -i '' -E "$2" $d/$1; cmp -s $d/$1 dags/$1 && echo "NOT APPLIED $1 $2"; r=$(dagu test $d 2>&1 | grep -E '^(FAIL|ERROR)' | sed "s#$d/##" | head -2 | tr '\n' ';'); echo "${r:-BLIND} <- $1 $2"; rm -r $d; }
m path-light.yaml 's/on_limit: fail, //' & m path-normal.yaml 's/limit: 3, on_limit/limit: 9, on_limit/' & m path-strict.yaml 's/depends: \[owner\]/depends: [tester]/' &
m round.yaml 's/exit_code: \[5\]/exit_code: [6]/' & m round-light.yaml 's/exit_code: \[4\]/exit_code: [9]/' & m path-normal.yaml '/^  wait:/d' & m path-strict.yaml 's/exit_code: \[3\]/exit_code: [3, 4]/' & m path-strict.yaml '/^  failure:/d' & wait
