#!/bin/bash
# spec_scen.sh PREFIX : a big idea. First the goal and a yes to it, then the requirements and a yes to them; the owner's project gets papers on a branch and nothing else.
. "$(dirname "$0")/../place.sh"; export SHPT_CHECKS=1 QUIET=1; python3 "$F/place.py"; C=$F/checks; p=$1; t=$(mktemp -d /private/tmp/spec.XXXXXX); S=$H/bin/shapito
is(){ [ "$2" = "$3" ] && echo "ok   $1" || { echo "WRONG $1: got «$2», must be «$3»"; echo x >> $t/bad; }; }
new(){ mkdir -p $t/$1; cd $t/$1; git init -q; git config user.name Owner; git config user.email o@o; echo '# Calc' > README.md; [ -n "$2" ] || cp $C/projects/project-ok/*.py .; git add -A; git commit -qm start; cd "$H"; }
run(){ mkdir -p runs/$p$1; echo scout > runs/$p$1/plans-scout; printf '%s\n' $2 > runs/$p$1/plans-author-goal; printf '%s\n' $3 > runs/$p$1/plans-author-spec; printf '%s\n' ${4:-judge-accept} > runs/$p$1/plans-acceptor-spec; printf %s "$t/$1" > runs/$p$1/project-path
 echo '{"say":"Сначала требования.","order":{"path":"spec","task":"x","check":"none"}}' > runs/$p$1/order.json; dagu start --run-id=$p$1 path-spec -- RUN=$p$1 "BASE=$t/$1" "TASK=a big idea" > runs/$p$1.log 2>&1; }
go(){ printf "$2" | python3 "$F/ask.py" $p$1 >> $t/$1.out 2>&1; echo $?; }
ends(){ grep -c "\"role\": \"$2\", \"event\": \"start\"" runs/$p$1/journal.jsonl; }
branch(){ git -C $t/$1 branch --list 'shapito/*' | wc -l | tr -d ' '; }
forms(){ new d; run d "goal-asks goal-good" "spec-hole spec-good"; is "a goal that questions the owner went back" "$(ends d author-goal) $(grep -l 'a section of its own: Open' runs/${p}d/*-author-goal/brief.md | wc -l | tr -d ' ')" "2 1"
 go d 'да\n' > /dev/null; is "a criterion without a check went back unjudged" "$(ends d author-spec) $(ends d acceptor-spec) $(grep -l 'does not say how to check' runs/${p}d/*-author-spec/brief.md | wc -l | tr -d ' ')" "2 1 1"; }
whole(){ new a; was=$(cd $t/a; git status --porcelain; git log --all --format=%H); run a "goal-good goal-again" "spec-good spec-again"
 is "the goal waits for a yes, no requirements yet" "$(go a '') $(grep -c GOAL-ONE $t/a.out) $(ends a author-spec)" "1 1 0"
 is "what the scout saw reached the author, what it broke did not" "$(grep -l MARK-SCOUT runs/${p}a/*-author-goal/brief.md | wc -l | tr -d ' ') $(git -C runs/${p}a/project diff --name-only $(cat runs/${p}a/base) HEAD -- '*.py' | wc -l | tr -d ' ')" "1 0"
 is "sent back, agreed, left at the requirements" "$(go a 'OWNER-GOAL-WORDS\nда\n') $(grep -c GOAL-TWO $t/a.out) $(grep -c SHORT-WORDS $t/a.out) $(branch a)" "1 1 1 0"
 is "the first words reached both authors" "$(grep -l OWNER-GOAL-WORDS runs/${p}a/*-author-goal/brief.md | wc -l | tr -d ' ') $(grep -l OWNER-GOAL-WORDS runs/${p}a/*-author-spec/brief.md | wc -l | tr -d ' ')" "1 1"
 is "a goal return is not taken for one of the requirements" "$(grep -c '"returned"' runs/${p}a/journal.jsonl)" 1
 is "sent back once more, then taken" "$(go a 'OWNER-SPEC-WORDS\nда\n') $(branch a) $(grep -l OWNER-SPEC-WORDS runs/${p}a/*-author-spec/brief.md | wc -l | tr -d ' ')" "0 1 1"
 git clone -q -b shapito/${p}a $t/a $t/a2 && cd $t/a2 || { is "a branch to look at" none one; return; }; is "the branch holds papers only, all accepted, without drafts" "$($S status | cut -d' ' -f1 | sort | uniq -c | xargs) $(git diff --name-only HEAD~1 | grep -v '^.sdd/' | sort | xargs)" "3 accepted docs/shapito/${p}a/context.md docs/shapito/${p}a/goal.md docs/shapito/${p}a/spec.md"
 is "the commit says what it is" "$(git log -1 --format=%s)" "Требования: Requirements"; is "ready for the next stage" "$($S ready ${p}a > /dev/null; echo $?)" 0; is "no lock of ours in it" "$(git ls-files .sdd/lock)" ""; is "both yes are the owner's" "$(grep '"decided"' .sdd/journal.jsonl | grep -c '"owner"')" 2; cd "$H"
 is "their project has not moved" "$(cd $t/a; git status --porcelain; git log --format=%H)" "$was"; }
empty(){ new b empty; run b goal-good spec-good "judge-reject"; is "an empty project: no scout" "$(ends b scout)" 0
 is "judged twice, shown with the reason" "$(go b 'да\n') $(ends b acceptor-spec) $(grep -c 'НЕ принял' $t/b.out)" "1 2 1"; is "taken against the judge" "$(go b 'да\n') $(branch b) $(grep -c took-against runs/${p}b/journal.jsonl)" "0 1 1"; }
odd(){ new e; mkdir $t/e/site $t/away; cd $t/e; ln -s $t/away docs; echo '*.md' > .gitignore; git add -A; git commit -qm odd; cd "$H"; run e "goal-long goal-again" spec-asks
 is "a goal too long to read went back" "$(grep -l 'the owner reads 300' runs/${p}e/*-author-goal/brief.md | wc -l | tr -d ' ')" 1; is "refused drafts wait for their author, though the project ignores them" "$(go e '') $(ends e author-goal) $(git -C runs/${p}e/project log --format=%s | grep -c author)" "1 2 2"
 python3 -c "
import sys; sys.path.insert(0, '$F'); import papers; w = papers.Papers('${p}e'); g = w.docs()['goal']; w.tool('approve', g[1], '-rev', g[2], '-as', 'owner'); w.commit('goal agreed')"; is "a yes that was cut off is written down again" "$(go e 'да\n') $(grep -c 'Sum is right' $t/e.out)" "1 1"; is "a question at the requirements does not throw the goal away" "$(ls runs/${p}e/question.md 2> /dev/null)" ""
 is "a link does not lead the papers out" "$(go e 'да\n') $(ls $t/away | wc -l | tr -d ' ') $(git -C $t/e ls-tree -r --name-only shapito/${p}e | grep -c '^shapito-docs/.*md$')" "0 0 3"
 python3 "$F/merge.py" ${p}e gate > /dev/null; is "what was judged is still the last version" $? 0; is "but it is written down" "$(grep -c '"unasked"' runs/${p}e/journal.jsonl)" 1
 rm runs/${p}e/delivered; python3 "$F/merge.py" ${p}e deliver > /dev/null; is "a delivery cut off at the end is finished" "$? $(cat runs/${p}e/delivered)" "0 shapito/${p}e"
 rm runs/${p}e/delivered; git -C $t/e update-ref refs/heads/shapito/${p}e HEAD; python3 "$F/merge.py" ${p}e deliver > /dev/null 2>&1; is "a branch that is not ours is left alone" "$? $(ls runs/${p}e/delivered 2> /dev/null)" "1 "
 mkdir $t/sub; cd $t/sub; git init -q; ln -s $t/away shapito-docs; mkdir docs; git update-index --add --cacheinfo 160000,$(git -C $t/e rev-parse HEAD),docs; is "nowhere to put the papers: said, not written through a link" "$(python3 -c "
import sys, pathlib; sys.path.insert(0, '$F'); import papers; papers.folder(pathlib.Path('.'), 'x')" 2>&1)" "docs and shapito-docs both lead out of the project"; rm shapito-docs; git rm -q --cached docs; git update-index --add --cacheinfo 160000,$(git -C $t/e rev-parse HEAD),docs/_theme; is "docs that hold another project are still docs" "$(python3 -c "
import sys, pathlib; sys.path.insert(0, '$F'); import papers; print(papers.folder(pathlib.Path('.'), 'x'))")" docs/shapito/x; git rm -q --cached docs/_theme; git update-index --add --cacheinfo 160000,$(git -C $t/e rev-parse HEAD),docs; is "docs of another project are left alone" "$(python3 -c "
import sys, pathlib; sys.path.insert(0, '$F'); import papers; print(papers.folder(pathlib.Path('.'), 'x'))")" shapito-docs/x; cd "$H"; }
many(){ new f empty; run f goal-good "spec-many spec-good"; go f 'да\n' > /dev/null; is "more than a person can read went back" "$(ends f author-spec) $(ends f acceptor-spec) $(grep -l '41 criteria, 40 at most' runs/${p}f/*-author-spec/brief.md | wc -l | tr -d ' ')" "2 1 1"; }
forge(){ new c; run c "goal-signs goal-good" spec-good; is "an author who writes the journal of documents is refused" "$(grep -c 'files outside the role' runs/${p}c/journal.jsonl) $(ends c author-goal)" "1 2"; }
set -- ${2:-whole forms empty forge odd many}; for x; do $x & done; wait; [ ! -e $t/bad ] && rm -rf $t || { tail -n 25 $t/*.out; echo $t; exit 1; }
