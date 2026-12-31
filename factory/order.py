#!/usr/bin/env python3
"""The door of the factory. It takes an order the owner said yes to, does what it says and decides nothing.
order.py start ID FILE PROJECT : check, write down, start the path that is written in the order
order.py need ID [PATH]       : called by the first step of every path and by every real step; refuses without such an order
Exit 2: there is something to ask, printed as {"ask": ...}."""
import json, os, pathlib, shutil, subprocess, sys, time, effort, place, talk
F = place.F
ASK = '\n\nIf something that matters is not said here and the project does not answer it, do not guess: write the question for the owner to /notes/question.md, in plain Russian, and stop.'
def text(o): return f"{o['task'].strip()}\n\nWho it is for: {o['for_whom']}\nReady when: {o['done_when']}\n{('The check does not pass yet: ' + o['red'] + chr(10)) if o.get('red') else ''}What a mistake costs: {o['if_wrong']}" + ASK
def cut(w, project):
    """An order cut from requirements whose goal the owner approved needs no yes of its own. Shapito says whether they are accepted and unchanged."""
    o = w.get('order'); spec = str(w.get('spec'))
    if not isinstance(o, dict) or talk.order_problem({**o, 'path': 'strict'}, []): no('В задании не хватает нужного. Его надо написать заново.')
    if o.get('path') not in ('normal', 'strict', 'story', 'task'): no('Облегчённую проверку можно выбрать только с твоего согласия. Согласен?')
    s = lambda *a: subprocess.run([place.H / 'bin/shapito', *a], cwd=project, capture_output=True, text=True)
    line = [l.split() for l in s('status').stdout.split('\n') if l.split()[1:2] == [spec]]
    if not line or line[0][0] != 'accepted' or s('ready', line[0][2]).returncode: no('Требования, на которые ссылается задание, не приняты или изменились.')
    return o
def read(f, project=None):
    try: w = json.loads(pathlib.Path(f).read_text())
    except (OSError, ValueError): w = None
    if project and isinstance(w, dict) and 'spec' in w and 'approved' not in w: return cut(w, project)
    p = subprocess.run([sys.executable, F / 'talk.py', 'check', f], capture_output=True, text=True)
    if p.returncode: print(p.stdout.strip() or json.dumps({'ask': 'Задание не читается.'}, ensure_ascii=False)); sys.exit(2)
    return json.loads(p.stdout)
def no(why): print(json.dumps({'ask': why}, ensure_ascii=False)); sys.exit(2)
def path_of(f):
    try: return json.loads(f.read_text())['order']['path']
    except (ValueError, KeyError, TypeError): return None
def need(run, path=None, task=None):
    f = place.RUNS / run / 'order.json'
    if not f.exists(): no('Нет задания, с которым ты согласился.')
    q = place.RUNS / run / 'project-path'; c = place.RUNS / run / 'project'; o = read(f, c if path_of(f) in ('story', 'task') and (c / '.sdd').exists() else q.read_text() if q.exists() else None)
    if path and path != 'path-' + o['path']: no('Работу запускают не так, как ты согласился.')
    if task is not None and task.strip() != text(o).strip(): no('Работа отличается от той, с которой ты согласился.')
    return o
if __name__ == '__main__':
    a = sys.argv[1:]
    if a[0] == 'need': need(*a[1:3]); sys.exit()
    run, f, project = a[1:4]; o = read(f, project); R = place.RUNS / run; dag = 'path-' + o['path']
    if not (F / f'dags/{dag}.yaml').exists(): no('Фабрика не пишет ответов и исследований. Что нужно сделать?')
    if R.exists(): sys.exit(f'{run} was already used')
    effort.table()  # a broken one must not use up the order
    R.mkdir(parents=True); shutil.copy(f, R / 'order.json'); w = json.loads((R / 'order.json').read_text()); (R / 'project-path').write_text(str(pathlib.Path(project).resolve()))
    with open(R / 'journal.jsonl', 'a') as j: j.write(json.dumps({'at': round(time.time(), 2), 'role': 'owner' if 'approved' in w else 'shapito', 'event': 'order', 'path': o['path'], 'why': o['why'], 'lowered': o.get('lowered', ''), **({'spec': w['spec']} if 'approved' not in w else {**({'rated': {**rated, **({'by': w['by']} if w.get('by') else {})}} if (rated := {k: o[k] for k in talk.RATING if k in o}) else {}), 'offered': w['offered'], 'said': w['say'], 'words': w['approved']['words'], 'digest': w['approved']['digest']})}, ensure_ascii=False) + '\n')
    effort.settle(R, o)
    place.dags(); env = {**os.environ, 'DAGU_HOME': str(place.H / 'dagu')}
    with open(place.RUNS / f'{run}.log', 'w') as log: rc = subprocess.run(['dagu', 'start', f'--run-id={run}', dag, '--', f'RUN={run}', 'FAKE=0', 'TASK=' + text(o), 'BASE=' + str(pathlib.Path(project).resolve())], stdout=log, stderr=log, env=env).returncode
    q = R / 'question.md'
    if q.exists(): no(q.read_text().strip())
    sys.exit(rc)
