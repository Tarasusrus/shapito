#!/bin/bash
# project_scen.sh PREFIX : a git project of the owner. Taken: one commit on a branch of its own, nothing else moves. Sent back: the words arrive. Refused or red from the start: nothing appears.
. "$(dirname "$0")/../place.sh"; export SHPT_CHECKS=1 QUIET=1; python3 "$F/place.py"; C=$F/checks; p=$1; t=$(mktemp -d /private/tmp/proj.XXXXXX)
is(){ [ "$2" = "$3" ] && echo "ok   $1" || { echo "WRONG $1: got «$2», must be «$3»"; bad=1; }; }
new(){ mkdir -p $t/$1; cd $t/$1; git init -q; git config user.name Owner; git config user.email o@o; cp $C/projects/project-ok/*.py .; [ -z "$2" ] || echo "$2" > test_calc.py; echo secret > $t/secret; ln -s $t/secret out; git add -A; git commit -qm start; echo '# mine' >> calc.py; echo note > note.txt; echo staged > s.txt; git add s.txt; cd "$H"; }
shot(){ (cd $t/$1; git status --porcelain=v2 --branch; git diff; git diff --cached; git log --all --format=%H; cat calc.py note.txt) | shasum; }
run(){ mkdir -p runs/$p$1; printf '%s\n' $2 > runs/$p$1/plans-coder; echo ${4:-acceptor-accept} > runs/$p$1/plans-acceptor; echo architect > runs/$p$1/plans-planner; printf %s "$t/${1%-1}" > runs/$p$1/project-path
 python3 -c "import json;json.dump({'say':'Сложение станет верным.','order':{'path':'${3:-light}','task':'x','check':'python3 test_calc.py && ! cat out 2> /dev/null'${5:+,$5}}},open('runs/$p$1/order.json','w'))"
 dagu start --run-id=$p$1 path-${3:-light} -- RUN=$p$1 "BASE=$t/${1%-1}" "TASK=write add" > runs/$p$1.log 2>&1; }
taken(){ new a; was=$(shot a); run a coder-good; is "nothing in the project before the yes" "$(shot a)" "$was"
 printf 'да\n' | python3 "$F/ask.py" ${p}a > $t/a.out 2>&1; is "taken" "$?" 0; b=shapito/${p}a
 is "one commit on its own branch, by the owner" "$(git -C $t/a log --format='%an %s' HEAD..$b)" "Owner Сложение станет верным."; is "it grows from the last commit" "$(git -C $t/a rev-parse $b~1)" "$(git -C $t/a rev-parse HEAD)"
 is "their unsaved edit is not in it" "$(git -C $t/a show $b:calc.py | grep -c 'mine\|return a + b')" 1; git -C $t/a update-ref -d refs/heads/$b; is "and nothing else has moved" "$(shot a)" "$was"; }
back(){ new b; run b "coder-good own-good"; printf 'OWNER-WORDS-42\nда\n' | python3 "$F/ask.py" ${p}b > $t/b.out 2>&1; is "sent back, then taken" "$? $(git -C $t/b branch --list 'shapito/*' | wc -l | tr -d ' ')" "0 1"
 is "one return, one more round" "$(grep -c '"coder", "event": "start"' runs/${p}b/journal.jsonl) $(dagu status --run-id=${p}b path-light 2> /dev/null | grep -c 'light (.*×')" "2 0"; is "the words reached the coder" "$(grep -l OWNER-WORDS-42 runs/${p}b/*-coder/brief.md | wc -l | tr -d ' ')" 1; }
left(){ new c; was=$(shot c); run c coder-good; python3 "$F/ask.py" ${p}c < /dev/null > $t/c.out 2>&1; is "left without an answer" "$? $(grep -c ждёт $t/c.out)" "1 1"; is "nothing appeared" "$(shot c)" "$was"; }
red(){ new d 'assert 0, "\x1b[31mRED-FROM-START"'; was=$(shot d); echo OWNER-WORDS-42 > $t/said; mkdir -p runs/${p}d-1; cp $t/said runs/${p}d-1/owner-said.md; run d-1 coder-good
 cat > $t/agent.py <<'A'
import json, sys
l = json.load(sys.stdin)['turns'][-1]
print(json.dumps({'ask': 'So: ' + l['text'][-300:]} if l['who'] == 'factory' else {'say': 'Сложение.', 'order': dict(task='x', for_whom='me', done_when='x', check='python3 test_calc.py', if_wrong='x', importance='low', urgency='none', path='light', why='x')}))
A
 export TALK_AGENT="python3 $t/agent.py"; printf 'сложение\nда\n' | python3 "$F/talk.py" talk orders/${p}d.json > /dev/null
 python3 "$F/ask.py" ${p}d-1 < /dev/null > $t/d.out 2>&1; is "red from the start: asks about it" "$(grep -q RED-FROM-START $t/d.out && echo asks)" asks; is "with what the owner had said before" "$(grep -c OWNER-WORDS-42 $t/d.out)" 1
 new j; run j coder-good light '' "'red':'no tests yet','check':'nosuchprogram'"; is "a check that cannot run stops the work, explained or not" "$(tail -1 runs/${p}j/question.md | grep -c 'not found')$(grep -c '"coder", "event": "start"' runs/${p}j/journal.jsonl)" 10
 new m; run m coder-good light '' "'red':'the script is the work','check':'./new.sh; test -f calc.py'"; is "a check that the work will create does not stop it" "$(grep -c '"coder", "event": "start"' runs/${p}m/journal.jsonl)" 1
 git -C $t/m config user.useConfigOnly true; git -C $t/m config --unset user.email; is "git does not know the owner: said before the work" "$(cd $t/m; HOME=$t python3 "$F/ask.py" < /dev/null 2>&1 | cut -c1-12)" "Git не знает"
 is "no agent was started" "$(grep -c '"coder", "event": "start"' runs/${p}d-1/journal.jsonl)" 0; is "nothing appeared then" "$(shot d)" "$was"; }
against(){ new f; was=$(shot f); run f coder-good normal acceptor-reject
 python3 "$F/ask.py" ${p}f < /dev/null > $t/f.out 2>&1; is "the checkpoint and review journal are shown" "$? $(grep -c 'Предел приёмок' $t/f.out) $(grep -c 'remarks.jsonl' $t/f.out)" "0 1 1"
 is "three reviews retain the rejection and create a local branch" "$(grep -c '"role": "acceptor", "event": "start"' runs/${p}f/journal.jsonl) $("$F/verdict.sh" ${p}f) $(git -C $t/f branch --list 'shapito/*' | wc -l | tr -d ' ')" "3 reject 1"
 git -C $t/f update-ref -d refs/heads/shapito/${p}f; is "the owner's worktree, index and branch stay intact" "$(shot f)" "$was"; }
killed(){ new g; mkdir -p runs/${p}g; run g "slow-coder coder-good" & for i in $(seq 60); do grep -qs '"coder", "event": "start"' runs/${p}g/journal.jsonl && break; sleep .5; done; sleep 2; pkill -9 -f "run-id=${p}g"; wait 2> /dev/null; pkill -9 -f "shpt-${p}g-"; was=$(shot g)
 python3 "$F/ask.py" ${p}g < /dev/null > $t/g.out 2>&1; is "killed in the middle: said so" "$? $(grep -c остановилась $t/g.out) $(shot g)" "1 1 $was"
 printf 'да\nда\n' | python3 "$F/ask.py" ${p}g >> $t/g.out 2>&1; is "and goes on to the end" "$? $(git -C $t/g branch --list 'shapito/*' | wc -l | tr -d ' ')" "0 1"; }
stuck(){ new l; run l "coder-bad coder-bad coder-bad coder-good" normal; printf 'да\nда\n' | python3 "$F/ask.py" ${p}l > $t/l.out 2>&1; is "three rounds gave nothing, three more after a yes" "$? $(grep -c остановилась $t/l.out) $(git -C $t/l branch --list 'shapito/*' | wc -l | tr -d ' ')" "0 1 1"; }
two(){ new h; run h coder-good & sleep 1; ln -s h $t/i; run i coder-good & wait
 for x in h i; do printf 'да\n' | python3 "$F/ask.py" $p$x > $t/$x.out 2>&1 & done; wait; is "two works in one project at once" "$(git -C $t/h branch --list 'shapito/*' | wc -l | tr -d ' ')" 2; }
login(){ new k; mkdir -p $t/no $t/codex; printf '#!/bin/sh\nexit 44\n' > $t/no/security; printf '#!/bin/sh\nexit 0\n' > $t/no/yes; chmod +x $t/no/*; mkdir $t/yes; mv $t/no/yes $t/yes/security
 k(){ (cd $t/k; PATH=$t/$1:$PATH SHPT_CODEX_HOME=$t/codex python3 "$F/ask.py" < /dev/null 2>&1); }; is "no login in Claude: said at once" "$(k no)" "Нет входа в Claude для Shapito: некому работать. Сделай его: shapito login"
 is "no login in Codex: nobody is put in its place" "$(k yes)" "Нет входа в Codex для Shapito: некому проверять чужую работу. Сделай его: shapito login"; }
set -- ${2:-taken back left red against killed stuck two login}; for x; do $x; done; [ -z "$bad" ] && rm -rf $t || { tail -n 25 $t/*.out; echo $t; }; exit ${bad:-0}
