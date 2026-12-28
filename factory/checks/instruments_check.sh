#!/bin/bash
# instruments_check.sh PREFIX : what the strategy names must be used, by a role without a shell too. No use, no work.
. "$(dirname "$0")/../place.sh"; export SHPT_CHECKS=1 QUIET=1; p=$1; t=$(mktemp -d /private/tmp/ins.XXXXXX)
one(){ # name, role, plan, strategy, outcome, words of the reason
 mkdir -p runs/$p$1; printf '%s' "$4" > runs/$p$1/strategy.json; python3 "$F/step.py" $p$1 $2 x --plan "$F/checks/plans/$3.json" > $t/$1 2>&1
 python3 -c "import json,sys;e=json.loads(open('$t/$1').read().strip().split('\n')[-1]);sys.exit(e['outcome']!='$5' or '''$6''' not in e.get('why',''))" && echo "ok   $1" || { echo "WRONG $1: $(tail -c 300 $t/$1)"; echo x >> $t/bad; }; }
N='{"*": {"architect": ["no-todo"]}}'; S='{"*": {"architect": ["sorts"]}}'; X='{"*": {"probe-architect-codex": ["no-todo"]}}'
one uses architect i-uses "$N" done & one says architect i-says "$N" refused-result "no-todo was never run" & one fails architect i-fails "$N" refused-result "must pass" & wait
one after architect i-after "$N" refused-result "other files" & one once architect i-once "$S" refused-result "other files" & one twice architect i-twice "$S" done & wait
mkdir -p $t/ig/docs; (cd $t/ig; git init -q; git config user.name o; git config user.email o@o; echo 'docs/' > .gitignore; git add -A; git commit -qm s); BASE=$t/ig one ignored architect i-after "$N" refused-result "other files" & one codex probe-architect-codex i-codex "$X" done & one others architect architect '{"*": {"coder": ["no-todo"]}, "strict": {"architect": ["no-todo"]}}' done
one unknown architect i-uses '{"*": {"architect": ["not-there"]}}' refused "not-there"; one outside architect i-uses '{"*": {"architect": ["../roles"]}}' refused "not a name"; one typo-role architect i-uses '{"*": {"architekt": ["no-todo"]}}' refused "no role"; one typo-path architect i-uses '{"strickt": {"architect": ["no-todo"]}}' refused "no path"; one broken architect i-uses '{"*": ["no-todo"]}' refused "strategy"; wait
o=$(python3 -c "import json;print(*json.load(open('$(ls -d runs/${p}uses/[0-9]*-architect)/out/offered.json')))"); case " $o " in *" Bash "*) echo "WRONG a shell came with it: $o"; echo x >> $t/bad;; *mcp__bench__stage*) echo "ok   the instrument came without a shell";; *) echo "WRONG not offered: $o"; echo x >> $t/bad;; esac
python3 - "$F" <<'P' && echo "ok   the strategy we ship can be carried out" || echo x >> $t/bad
import json, os, sys; os.environ.pop('SHPT_CHECKS'); sys.path.insert(0, sys.argv[1]); import instruments, place
for p, roles in json.load(open(place.F / 'strategy.json')).items():
    for r in roles: assert (place.F / 'roles' / f'{r}.json').exists(), f'no such role: {r}'; instruments.of(r, p)
P
[ ! -e $t/bad ] && rm -rf $t || exit 1
