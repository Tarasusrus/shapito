#!/bin/bash
# ask.sh NAME [BASE] : the only door for a person. The talk, the yes, the work; a question of the factory comes back into the talk.
. "$(dirname "$0")/place.sh"; export TALK_AGENT="python3 $F/understand.py"; n=$1; b=${2:-project}; mkdir -p orders; f=orders/$n.json; i=1
python3 "$F/talk.py" talk $f || exit $?
while :; do
 id=$n-$i; echo "Работаю."; python3 "$F/order.py" start $id $f $b > /tmp/$id.start 2>&1; rc=$?
 [ -f runs/$id/question.md ] || break
 i=$((i+1)); [ $i -gt 4 ] && { echo "Слишком много вопросов, остановился."; exit 3; }
 g=orders/$n-$i.json; python3 "$F/talk.py" talk $g --after $f runs/$id/question.md || exit $?; f=$g
done
[ $rc = 0 ] && echo "Работа сделана и ждёт твоего решения. Посмотреть: $PWD/runs/$id/project" || { echo "Не получилось."; cat /tmp/$id.start; exit $rc; }
