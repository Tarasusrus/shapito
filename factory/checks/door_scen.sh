#!/bin/bash
# door_scen.sh PREFIX : attempts to get work from the factory without the owner's yes, and a question on the way back
. "$(dirname "$0")/../place.sh"; export SHPT_CHECKS=1 QUIET=1; C=$F/checks; p=$1; t=/tmp/door-$p; mkdir -p $t
cat > $t/agent.py <<'A'
import json,sys
o=dict(task='write add(a, b) in calc.py',for_whom='me',done_when='tests pass',check='python3 test_calc.py',if_wrong='nothing',importance='low',urgency='none',path='light',why='small',kind='feature',size='small',undo='easy')
t=json.load(sys.stdin)['turns']
if t[-1]['who']=='factory': print(json.dumps({'ask':'Какую валюту взять?'}))
else: print(json.dumps({'say':'Сделаю сложение.','order':o,'by':{'model':'m'}}))
A
export TALK_AGENT="python3 $t/agent.py"
is(){ [ "$2" = "$3" ] && echo "ok   $1" || { echo "WRONG $1: got $2, must be $3"; bad=1; }; }
printf 'сделай сложение\nда\n' | python3 $F/talk.py talk $t/ok.json > /dev/null; is "a yes gives an order" "$? $([ -f $t/ok.json ] && echo file)" "0 file"
printf 'сделай сложение\nну ладно\n' | python3 $F/talk.py talk $t/no.json > /dev/null; is "no yes, no order" "$? $([ -f $t/no.json ] && echo file)" "4 "
spoil(){ python3 - $t/ok.json $t/$1.json "$2" <<'P'
import json,sys
d=json.load(open(sys.argv[1])); exec(sys.argv[3]); json.dump(d,open(sys.argv[2],'w'))
P
python3 $F/order.py start $p$1 $t/$1.json $t > /dev/null; is "a spoilt order: $1" "$? $(ls -d runs/$p$1 2>/dev/null)" "2 "; }
spoil changed "d['order']['task']='wipe it'"
spoil noyes "d['approved']['words']='да, но'"
spoil hole "del d['order']['if_wrong']"
python3 $F/step.py ${p}x coder 'write add' > /dev/null; is "a real step without an order" $? 2
mkdir -p runs/${p}y; cp $t/ok.json runs/${p}y/order.json
python3 $F/step.py ${p}y coder 'wipe it' > /dev/null; is "a real step with other work" $? 2
python3 $F/order.py need ${p}y path-strict > /dev/null; is "another path" $? 2; python3 $F/order.py need ${p}y path-light; is "the agreed path" $? 0
dagu start --run-id=${p}z path-light -- RUN=${p}z FAKE=0 "TASK=wipe it" > runs/${p}z.log 2>&1; is "Dagu by hand without an order" "$? $(cat runs/${p}z/journal.jsonl 2>/dev/null | grep -c '"start"')" "1 0"
mkdir -p runs/${p}q; echo coder-asks > runs/${p}q/plans-coder; dagu start --run-id=${p}q path-light -- RUN=${p}q > runs/${p}q.log 2>&1
is "a question stops the work" "$? $(cat runs/${p}q/question.md) $(grep -c '"coder", "event": "start"' runs/${p}q/journal.jsonl) $(grep -c x=1 runs/${p}q/project/calc.py)" "1 В какой валюте считать? 1 0"
printf 'в рублях\nда\n' | python3 $F/talk.py talk $t/new.json --after $t/ok.json runs/${p}q/question.md > /dev/null; is "and comes back to the talk" "$? $(python3 $F/talk.py check $t/new.json > /dev/null; echo $?)" "0 0"
# what is expected of the work goes to the journal; an order from before that is still taken and nothing is made up for it
mkdir -p $t/still; printf '#!/bin/sh\nexit 0\n' > $t/still/dagu; chmod +x $t/still/dagu
PYTHONPATH=$F python3 - $t/ok.json $t/before.json <<'P'
import json,sys,talk
d=json.load(open(sys.argv[1])); [d['order'].pop(k) for k in talk.RATING]; d['approved']['digest']=talk.digest(d['order'],d['say']); d.pop('by',None); json.dump(d,open(sys.argv[2],'w'))
P
rated(){ PATH=$t/still:$PATH python3 $F/order.py start $p$1 $t/$2.json $t > /dev/null; echo "$? $(python3 -c "import json; e=json.loads(open('runs/$p$1/journal.jsonl').readline()); print(e['event'], json.dumps(e.get('rated')))")"; }
is "the journal keeps what was expected and who said so" "$(rated r1 ok)" '0 order {"kind": "feature", "size": "small", "undo": "easy", "by": {"model": "m"}}'
is "an order from before the rating" "$(rated r2 before)" "0 order null"
# an order cut from requirements: only from accepted, unchanged ones, and never with a lighter check
S="$H/bin/shapito"; mkdir $t/spec; cd $t/spec; git init -q; $S init > /dev/null; body(){ printf '# g\n\n## Problem\nx\n\n## Outcome\nx\n\n## Out of scope\nx\n\n## Assumptions\nx\n' >> g.md; }
$S new -kind context -work w -path c.md -as agent > /dev/null; printf '## Decided\nx\n\n## Rejected\nx\n\n## Direction\nx\n\n## Open\nx\n\n## Sources\nx\n' >> c.md; X=$(sed -n 's/^id: //p' c.md); $S revise $X -base 1 -as agent > /dev/null; $S check > /dev/null
$S new -kind goal -work w -path g.md -from $X@2 -as agent > /dev/null; body; G=$(sed -n 's/^id: //p' g.md); $S revise $G -base 1 -as agent > /dev/null; $S check > /dev/null
$S new -kind spec -work w -path s.md -from $G@2 -as agent > /dev/null; printf '# s\n\n### REQ-1 a\nProblem: x\n- AC-1.1 WHEN a THEN b SHALL c. Check: d\n\n## Limits\nx\n' >> s.md; Q=$(sed -n 's/^id: //p' s.md); $S revise $Q -base 1 -as agent > /dev/null
order(){ python3 -c "
import json,sys
o=json.load(open('$t/ok.json'))['order']; o['path']='$1'; json.dump({'spec':'$Q@$2','order':o},open('$t/cut.json','w'))"; }
may(){ python3 -c "
import sys; sys.path.insert(0,'$F'); import order; order.read('$t/cut.json','$t/spec')" > /dev/null; echo $?; }
order normal 2; is "requirements without an approved goal" $(may) 2
$S approve $G -rev 2 -as owner > /dev/null; $S check > /dev/null; is "requirements of an approved goal" $(may) 0
order light 2; is "a lighter check without a yes" $(may) 2; order normal 1; is "another revision of the requirements" $(may) 2
order normal 2; echo more >> s.md; is "requirements changed since" $(may) 2; cd "$H"
# the bell: for a work with a yes, never for a check, whatever Dagu hands on
mkdir -p $t/bell; printf '#!/bin/sh\necho rang >> %s/rung\n' $t > $t/bell/osascript; chmod +x $t/bell/osascript; bell(){ rm -f $t/rung; (unset QUIET; PATH=$t/bell:$PATH DAG_RUN_ID=$1 "$F/notify.sh" word); cat $t/rung 2> /dev/null; }
cp $t/ok.json runs/${p}y/order.json; is "the bell rings for a work with a yes" "$(bell ${p}y)" rang; is "not for a check" "$(bell ${p}q)" ""; mkdir -p runs/${p}w; echo '{"order": {}}' > runs/${p}w/order.json; is "nor without a yes" "$(bell ${p}w)" ""; echo '{"spec": "S@2", "order": {}}' > runs/${p}w/order.json; is "but for one cut from requirements" "$(bell ${p}w)" rang; touch runs/${p}y/plans-coder; is "nor for a scripted one" "$(bell ${p}y)" ""
exit ${bad:-0}
