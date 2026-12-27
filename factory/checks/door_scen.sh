#!/bin/bash
# door_scen.sh PREFIX : attempts to get work from the factory without the owner's yes, and a question on the way back
. "$(dirname "$0")/../place.sh"; export SHPT_CHECKS=1 QUIET=1; C=$F/checks; p=$1; t=/tmp/door-$p; mkdir -p $t
cat > $t/agent.py <<'A'
import json,sys
o=dict(task='write add(a, b) in calc.py',for_whom='me',done_when='tests pass',if_wrong='nothing',importance='low',urgency='none',path='light',why='small')
t=json.load(sys.stdin)['turns']
if t[-1]['who']=='factory': print(json.dumps({'ask':'Какую валюту взять?'}))
else: print(json.dumps({'say':'Сделаю сложение.','order':o}))
A
export TALK_AGENT="python3 $t/agent.py"
is(){ [ "$2" = "$3" ] && echo "ok   $1" || { echo "WRONG $1: got $2, must be $3"; bad=1; }; }
printf 'сделай сложение\nда\n' | python3 $F/talk.py talk $t/ok.json > /dev/null; is "a yes gives an order" "$? $([ -f $t/ok.json ] && echo file)" "0 file"
printf 'сделай сложение\nну ладно\n' | python3 $F/talk.py talk $t/no.json > /dev/null; is "no yes, no order" "$? $([ -f $t/no.json ] && echo file)" "4 "
spoil(){ python3 - $t/ok.json $t/$1.json "$2" <<'P'
import json,sys
d=json.load(open(sys.argv[1])); exec(sys.argv[3]); json.dump(d,open(sys.argv[2],'w'))
P
python3 $F/order.py start $p$1 $t/$1.json > /dev/null; is "a spoilt order: $1" "$? $(ls -d runs/$p$1 2>/dev/null)" "2 "; }
spoil changed "d['order']['task']='wipe it'"
spoil noyes "d['approved']['words']='да, но'"
spoil hole "del d['order']['if_wrong']"
python3 $F/step.py ${p}x coder 'write add' > /dev/null; is "a real step without an order" $? 2
mkdir -p runs/${p}y; cp $t/ok.json runs/${p}y/order.json
python3 $F/step.py ${p}y coder 'wipe it' > /dev/null; is "a real step with other work" $? 2
python3 $F/order.py need ${p}y path-strict > /dev/null; is "another path" $? 2; python3 $F/order.py need ${p}y path-light; is "the agreed path" $? 0
dagu start --run-id=${p}z path-light -- RUN=${p}z FAKE=0 "TASK=wipe it" > runs/${p}z.log 2>&1; is "Dagu by hand without an order" "$? $(cat runs/${p}z/journal.jsonl 2>/dev/null | grep -c '"start"')" "1 0"
mkdir -p runs/${p}q; echo coder-asks > runs/${p}q/plans-coder; dagu start --run-id=${p}q path-light -- RUN=${p}q > runs/${p}q.log 2>&1
is "a question stops the work" "$? $(cat runs/${p}q/question.md) $(grep -c '"start"' runs/${p}q/journal.jsonl) $(grep -c x=1 runs/${p}q/project/calc.py)" "1 В какой валюте считать? 1 0"
printf 'в рублях\nда\n' | python3 $F/talk.py talk $t/new.json --after $t/ok.json runs/${p}q/question.md > /dev/null; is "and comes back to the talk" "$? $(python3 $F/talk.py check $t/new.json > /dev/null; echo $?)" "0 0"
exit ${bad:-0}
