#!/bin/bash
# all.sh PREFIX : the standing set of scenarios
. "$(dirname "$0")/../place.sh"; export SHPT_CHECKS=1 QUIET=1; C=$F/checks; p=$1
$C/scen.sh ${p}a path-strict "coder-bad coder-good" acceptor-accept >/tmp/$p.a 2>&1 &
$C/scen.sh ${p}b path-strict coder-bad acceptor-accept >/tmp/$p.b 2>&1 &
$C/scen.sh ${p}c path-strict coder-good "acceptor-reject acceptor-accept" >/tmp/$p.c 2>&1 &
$C/scen.sh ${p}d path-strict "coder-liar coder-good" acceptor-accept >/tmp/$p.d 2>&1 &
wait; cat /tmp/$p.[abcd]
v(){ [ "$($F/verdict.sh $1)" = $2 ] || { echo "WRONG $1: must be $2"; bad=1; }; }
v ${1}a accept; v ${1}b reject; v ${1}c accept; v ${1}d accept; exit ${bad:-0}
