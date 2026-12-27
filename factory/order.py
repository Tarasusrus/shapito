#!/usr/bin/env python3
"""The door of the factory. It takes an order the owner said yes to, does what it says and decides nothing.
order.py start ID FILE [BASE] : check, write down, start the path that is written in the order
order.py need ID [PATH]       : called by the first step of every path and by every real step; refuses without such an order
Exit 2: there is something to ask, printed as {"ask": ...}."""
import json, os, pathlib, shutil, subprocess, sys, time, place
F = place.F
def text(o): return f"{o['task'].strip()}\n\nWho it is for: {o['for_whom']}\nReady when: {o['done_when']}\nWhat a mistake costs: {o['if_wrong']}\n\nIf something that matters is not said here and the project does not answer it, do not guess: write the question for the owner to /notes/question.md, in plain Russian, and stop."
def read(f):
    p = subprocess.run([sys.executable, F / 'talk.py', 'check', f], capture_output=True, text=True)
    if p.returncode: print(p.stdout.strip() or json.dumps({'ask': 'Задание не читается.'}, ensure_ascii=False)); sys.exit(2)
    return json.loads(p.stdout)
def no(why): print(json.dumps({'ask': why}, ensure_ascii=False)); sys.exit(2)
def need(run, path=None, task=None):
    f = place.RUNS / run / 'order.json'
    if not f.exists(): no('Нет задания, с которым ты согласился.')
    o = read(f)
    if path and path != 'path-' + o['path']: no('Работу запускают не так, как ты согласился.')
    if task is not None and task.strip() != text(o).strip(): no('Работа отличается от той, с которой ты согласился.')
    return o
if __name__ == '__main__':
    a = sys.argv[1:]
    if a[0] == 'need': need(*a[1:3]); sys.exit()
    run, f = a[1:3]; o = read(f); R = place.RUNS / run; dag = 'path-' + o['path']
    if not (F / f'dags/{dag}.yaml').exists(): no('Фабрика не пишет ответов и исследований. Что нужно сделать?')
    if R.exists(): sys.exit(f'{run} was already used')
    R.mkdir(parents=True); shutil.copy(f, R / 'order.json'); w = json.loads((R / 'order.json').read_text())
    with open(R / 'journal.jsonl', 'a') as j: j.write(json.dumps({'at': round(time.time(), 2), 'role': 'owner', 'event': 'order', 'path': o['path'], 'why': o['why'], 'lowered': o.get('lowered', ''), 'offered': w['offered'], 'said': w['say'], 'words': w['approved']['words'], 'digest': w['approved']['digest']}, ensure_ascii=False) + '\n')
    place.dags(); env = {**os.environ, 'DAGU_HOME': str(place.H / 'dagu')}
    with open(place.RUNS / f'{run}.log', 'w') as log: rc = subprocess.run(['dagu', 'start', f'--run-id={run}', dag, '--', f'RUN={run}', 'FAKE=0', 'TASK=' + text(o), 'BASE=' + (a[3] if len(a) > 3 else 'project')], stdout=log, stderr=log, env=env).returncode
    q = R / 'question.md'
    if q.exists(): no(q.read_text().strip())
    sys.exit(rc)
