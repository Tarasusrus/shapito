#!/usr/bin/env python3
"""The only door for a person, run in the folder of their project: the talk, the yes, the work, a question on the way back, taking it or sending it back.
shapito do          a new work
shapito do NAME     go on with a work that was left"""
import json, os, pathlib, re, subprocess, sys, time, papers, place, plan, review, contract, registry
F, H = place.F, place.H; PYT = sys.executable
os.environ.update(SHAPITO_HOME=str(H), DAGU_HOME=str(H / 'dagu'), DAGU_SCHEDULER_PORT='0', PATH=f"{H / 'bin'}:{os.environ['PATH']}", TALK_AGENT=os.environ.get('SHPT_CHECKS') == '1' and os.environ.get('TALK_AGENT') or f'{PYT} {F / "understand.py"}')
def git(*a): return subprocess.run(['git', *a], capture_output=True, text=True)
def inspect_passports(project):
    result = place.archive_passports(pathlib.Path(project))
    if result.returncode:
        sys.exit(result.stderr or result.stdout)
    if result.stdout:
        print(result.stdout, end='', flush=True)

def line(q):
    """What the owner typed; None if nobody is there."""
    print(q, flush=True)
    b = b''  # byte by byte: what comes after this line belongs to the talk
    while (c := os.read(0, 1)) not in (b'', b'\n'): b += c
    return b.decode(errors='replace').strip() if c or b else None
def note(run, kind, **k):
    """A word of the owner about the work, for the statistics. The factory does nothing with it."""
    with open(place.RUNS / run / 'journal.jsonl', 'a') as f: f.write(json.dumps({'at': round(time.time(), 2), 'role': 'owner', 'event': kind, **k}, ensure_ascii=False) + '\n')
def pick(q, names):
    """One of the names by its number. Other words are kept as they are, silence is no answer."""
    a = line(q)
    return {} if not a else {'as': names[int(a) - 1]} if a in map(str, range(1, len(names) + 1)) else {'said': a}
CAUSES = ('code', 'tests', 'order', 'environment', 'changed-mind'); HARMS = ('minor', 'major', 'critical')
def why_back(run, number):
    """The words are already on their way: nothing here can hold them up."""
    for _ in range(60):  # the process reads them first: whoever closes the window at the question has lost nothing
        if sum(e['event'] == 'returned' for e in events(run)) >= number: break
        time.sleep(.5)
    p = pick('Передал. Что было не так? 1 – код, 2 – тесты, 3 – задание, 4 – окружение, 5 – теперь хочу иначе. Не знаешь – просто Enter.', CAUSES)
    if p: note(run, 'return-cause', number=number, **p)
    return bool(p)
def broke_later(run):
    a = line('Потом в этой работе что-то сломалось? Ответь «да», если сломалось. Если нет – просто Enter.')
    if not a or not yes(a): return  # only a plain yes: any other words may mean that all is well
    a = line('Что именно?')
    if not a: return
    note(run, 'escaped', why=a)  # before the next question: the window may be closed there
    if p := pick('Насколько это серьёзно? 1 – мелочь, 2 – мешает работать, 3 – потеря денег, данных или доступа. Не знаешь – просто Enter.', HARMS): note(run, 'escaped-harm', **p)
    print('Записал. Исправить это можно новой работой: shapito do')
def ask(q, left=None):
    """left: what to say if nobody answers, when that is no loss."""
    global untouched
    a = line(q); untouched = False
    if a is not None: return a
    if left is not None: print(left); sys.exit()
    sys.exit('Разговор прервался. Работа ' + (run and f'ждёт тебя: shapito do {run}' or 'не начата.'))
def yes(a): return a.lower().rstrip('.!').strip() == 'да'
def events(run): return [json.loads(l) for l in open(place.RUNS / run / 'journal.jsonl')]
def dagu(*a): return subprocess.run(['dagu', *a], capture_output=True, text=True)
def older(run):
    """Critical defects that did not hold the work up. They are shown before the owner decides, those of single tasks too."""
    # The review of the whole part checks again what the reviews of its tasks took for old.
    paths = [place.RUNS / run] if review.history(place.RUNS / run) else sorted(p.parent for p in place.RUNS.glob(run + '-t*/reviews.jsonl'))
    found = list(dict.fromkeys((f['origin'], f['owner_note']) for p in paths for f in review.spared(review.history(p)) if not f.get('late')))
    for origins, title in ((('existing',), 'Серьёзные ошибки, которые проверяющий счёл старыми. Работу из-за них не возвращали:'),
                           (('unknown',), 'Серьёзные ошибки, о которых проверяющий не понял, старые они или новые:')):
        if notes := [note for origin, note in found if origin in origins]: print(f'\n{title}\n' + '\n'.join('- ' + note for note in notes))
    every = [place.RUNS / run, *sorted(p.parent for p in place.RUNS.glob(run + '-t*/reviews.jsonl'))]  # the review of the part does not repeat them
    late = {f['title']: f for p in every for f in review.spared(review.history(p)) if f.get('late')}.values()
    for proven, title in (('confirmed', 'Отложено в долг, случай из задачи или данных проекта:'), ('hypothetical', 'Отложено в долг, случай придуман проверяющим или не подтверждён:')):
        if notes := [f"{f['owner_note']} ({f['late']})" for f in late if registry.PROVEN[f.get('case')] == proven]: print(f'\n{title}\n' + '\n'.join('- ' + note for note in notes))
def remarks(run):
    R = place.RUNS / run
    paths = [R / 'remarks.jsonl']
    paths.extend(sorted(place.RUNS.glob(run + '-t*/remarks.jsonl')))
    if (R / 'review-limit').exists() or (R / 'owner-decides').exists():
        older(run)
        if (R / 'delivered').exists():
            print('Предел приёмок исчерпан. Проверенная версия сохранена в локальной ветке' + (' с открытыми замечаниями.' if any(review.rows(R / 'remarks.jsonl')) else '.'))
        else:
            print('Предел приёмок исчерпан. Сохранение проверенной версии ещё не завершено.')
    for path in paths:
        count = sum(1 for _ in review.rows(path))
        if count:
            print(f'Замечания для разбора ({count}) — {path}')
def told(run):
    """Short: what was done, how it was checked, what is open, how long it took."""
    e = events(run); R = place.RUNS / run
    last = lambda *who: next((x for x in reversed(e) if x['role'] in who and x['event'] == 'end' and x['outcome'] in ('done', 'old-tests') and x.get('text')), {})  # a refused try is not what is shown
    d = subprocess.run(['git', '-C', R / 'project', 'diff', '--stat', (R / 'base').read_text(), 'HEAD'], capture_output=True, text=True).stdout.strip().split('\n')
    mine = next((x for x in reversed(e) if x['role'] in ('coder', 'coder-codex') and x.get('text') and x.get('version') and not git('-C', R / 'project', 'merge-base', '--is-ancestor', x['version'], 'HEAD').returncode), {}) or last('coder', 'coder-codex')
    print('\nЧто изменилось:\n' + '\n'.join(d[-12:])); print('\nИсполнитель пишет:\n' + mine.get('text', 'ничего')[:900]); aside(run)
    v = json.loads((R / 'verdict').read_text())['version']; a = last('acceptor', 'acceptor-claude'); a = a if a and v.startswith(a['version']) else {}  # what it said about another version is not about this one
    if not accepted(run): print(f"\nПроверка проекта прошла, но второй агент {'не смог решить, годится ли работа' if verdict(run) == 'undecided' else 'работу НЕ принял'}:\n" + (a.get('owner') or a.get('text', ''))[:1500])
    else: print('\nПроверил другой агент:\n' + (a.get('owner') or a['text'])[:900] if a.get('text') else '\nПроверка проекта прошла. Второй агент работу не смотрел, как договорились.')
    older(run)
    u = [x.get('usage') or {} for x in e if x['event'] == 'end']; print(f"\nЗаняло {round((max(x['at'] for x in e if x['role'] != 'owner') - e[0]['at']) / 60)} мин, токенов: {sum(x.get('in', 0) + x.get('out', 0) for x in u) // 1000} тыс.")
def escalated(run):
    """Tasks that stand at the limit with serious defects open: debt or another repair is the owner's word."""
    for S in sorted(p.parent for p in place.RUNS.glob(run + '-t*/escalated')):
        if (S / 'delivered').exists(): continue
        history = review.history(S)
        last = history[-1] if history else {}
        end = (S / 'escalated').read_text()
        if not history:
            # A coder/check can fail before the first completed review. There is
            # no evidence to waive as debt; let the owner authorize one more try.
            print('Нет завершённой приёмки. Сама задача не принимается.')
            if not yes(ask('Ответь «да», чтобы повторить проверку и исправление. Без приёмки принять задачу в долг нельзя.', f'Вернуться: shapito do {run}')): return False
            review.returned(S, 'The owner asked to retry the stopped task; a completed review is still required.', git('-C', S / 'project', 'rev-parse', 'HEAD').stdout.strip())
            continue
        undecided = last.get('verdict') == 'undecided' or (S / 'verdict').exists() and json.loads((S / 'verdict').read_text()).get('verdict') == 'undecided'
        if undecided:
            print('\nВторой агент не смог подтвердить существенную проверку. Сама задача не принимается:\n' + review.undecided_details(last))
            prompt = 'Напиши, что проверить или какое недостающее доказательство предоставить. Записать отсутствие проверки в долг нельзя.'
        else:
            print(f"\n{'Одна причина дала несколько разных дефектов, нужен другой подход.' if end == 'REDESIGN' else 'Приёмки кончились, а серьёзные дефекты открыты.'} Сама задача не принимается:\n" + '\n'.join('- ' + (f['owner_note'] or f['title']) for f in review.blockers(last)))
            prompt = 'Ответь «долг», чтобы принять задачу и записать это в долг, или напиши, что исправить.'
        while True:
            a = ask(prompt, f'Вернуться: shapito do {run}')
            if not a: return False
            word = a.lower().rstrip('.!').strip()
            if word not in ('да', 'нет', 'ок') and not (undecided and word == 'долг'): break
        if word == 'долг': (S / 'take-as-debt').touch()
        else: review.returned(S, a, git('-C', S / 'project', 'rev-parse', 'HEAD').stdout.strip())
    return True
def aside(run):
    if (place.RUNS / run / 'set-aside').exists(): print('\nПоследняя правка не удалась. Показываю версию до неё, её видел второй агент.')
def paper(run):
    """The goal is shown whole: it is one page. Of the requirements, what they promise in short and where to read them."""
    R = place.RUNS / run; D = R / 'project' / papers.folder(R / 'project', run); e = events(run)
    if not (R / 'goal-agreed').exists(): print('\nВот цель, как её поняли:\n\n' + papers.body(D / 'goal.md').strip()); return
    last = lambda who, what='text': next((x.get(what) or x.get('text', '') for x in reversed(e) if x['role'] == who and x['event'] == 'end' and x['outcome'] == 'done'), '')
    t = papers.body(D / 'spec.md'); print('\nТребования готовы.\n' + last('author-spec')[:900] + '\n\n' + '\n'.join('- ' + (x or n) for n, x in re.findall(r'(?m)^### (REQ-\d+)\b[ \t:.–—-]*(.*)$', t)))
    if not accepted(run): print(f"\nВторой агент {'не смог решить, годятся ли они' if verdict(run) == 'undecided' else 'их НЕ принял'}:\n" + last('acceptor-spec', 'owner')[:1500])
    print(f"\nПрочитать целиком: {D / 'spec.md'}")
def stories(run):
    p = plan.Plan(run); L = p.data('stories')['stories']
    print(f"\nОбщий план: {len(L)} частей.\n" + '\n'.join(f"{i}. {x['title']} ({x.get('type', 'story')}, ~{x.get('estimated_tasks', '?')} задач): {x['why']}" for i, x in enumerate(L, 1)))
    reviews = [e for e in events(run) if e.get('role') == 'acceptor-stories' and e.get('event') == 'end' and e.get('outcome') == 'done']
    if reviews: print('\nНезависимая проверка: ' + (reviews[-1].get('owner') or reviews[-1].get('text') or 'Принято.')[:1200])
    print(f"\nПрочитать целиком: {p.file('stories')}")
def part(run):
    """Before the building: what the part gives and what it takes. After it: what was built and what the second agent says."""
    p = plan.Plan(run); x = p.story(); L = p.data('tasks')['tasks']; of = len(p.data('stories')['stories']); R = place.RUNS / run
    if not (R / 'begun').exists():
        later = p.data('tasks').get('later', []); j = next((y for y in reversed(events(run)) if y['role'] == 'acceptor-design' and y['event'] == 'end' and y['outcome'] == 'done'), {})
        doubt = '\n\nВторой агент возражал против устройства:\n' + (j.get('owner') or j.get('text', ''))[:900] + '\nЧто с этим будет: ' + p.data('tasks').get('settled', 'не сказано') if (R / 'notes-acceptor-design.md').exists() else ''
        print(f"\nЧасть {p.n} из {of}: {x['title']}\n{x['why']}\n\nЗадачи:\n" + '\n'.join('- ' + t['result'] for t in L) + (('\n\nВ этой части ещё не будет:\n' + '\n'.join('- ' + y for y in later)) if later else '') + (('\n\nГраницы приёмки для этих критериев:' + contract.for_owner(agreed, plan.dos(p.data('tasks')['tasks']))) if (agreed := p.data('tasks').get('contract')) else '') + doubt + f"\n\nЭто примерно {max(1, round(len(L) * 6 / 10)) * 10} минут работы агентов. Каждую задачу проверит второй агент, готовую часть посмотришь ты."); return
    e = events(run); last = next((y for y in reversed(e) if y['role'] == 'acceptor' and y['event'] == 'end' and y['outcome'] == 'done'), {})
    print(f"\nЧасть {p.n} из {of} готова: {x['title']}\n\nСделано:\n" + '\n'.join('- ' + t['result'] for t in L)); aside(run)
    print('\n' + ('Второй агент проверил всю часть и принял.' if accepted(run) else 'Второй агент ' + ('не смог решить, годится ли она' if verdict(run) == 'undecided' else 'её НЕ принял') + ':\n' + (last.get('owner') or last.get('text', ''))[:1500]))
    older(run)
    al = [y for f in place.RUNS.glob(run + '*/journal.jsonl') if f.parent.name == run or f.parent.name.startswith(run + '-t') for y in map(json.loads, open(f))]; u = [y.get('usage') or {} for y in al if y['event'] == 'end']
    print(f"\nАгенты работали {round(sum(y.get('sec', 0) for y in al if y['event'] == 'end') / 60)} мин, токенов: {sum(y.get('in', 0) + y.get('out', 0) for y in u) // 1000} тыс.\nПосмотреть целиком: {R / 'project'}")
def verdict(run): return json.loads((place.RUNS / run / 'verdict').read_text())['verdict']
def accepted(run): return verdict(run) == 'accept'
def wait(run, dag, was):
    """Until the process stops by itself or waits for the person again."""
    while True:
        time.sleep(2); s = place.state(run, dag)
        if s not in ('running', 'queued', 'not_started', 'unknown') and not (s == 'waiting' and len(events(run)) == was): return s
def named():
    if any(git('-C', project, 'var', x).returncode for x in ('GIT_AUTHOR_IDENT', 'GIT_COMMITTER_IDENT')): sys.exit('Git не знает, от чьего имени сохранить готовую работу. Задай имя и почту: git config user.name и git config user.email.')
def order(name, i): return place.ORDERS / (f'{name}-{i}.json' if i > 1 else f'{name}.json')
def talk(*a):
    rc = subprocess.run([PYT, F / 'talk.py', 'talk', *a]).returncode
    if rc: sys.exit(rc)
def start(name, i):
    """Until the work goes without a question. Every question and every new yes is a new order."""
    global run
    while True:
        run = f'{name}-{i}'; print(f'Работаю. Это займёт несколько минут, окно можно закрыть. Вернуться к работе: shapito do {run}', flush=True)
        subprocess.run([PYT, F / 'order.py', 'start', run, order(name, i), project], capture_output=True, text=True, start_new_session=True)
        if not question(): return
        i += 1
def question():
    """The work came back with a question: talk it over from where the talk ended."""
    q = place.RUNS / run / 'question.md'
    if not q.exists(): return False
    name, i = run.rsplit('-', 1); i = int(i)
    if not order(name, i + 1).exists(): talk(order(name, i + 1), '--after', order(name, i), q)
    return True
run = None; untouched = len(sys.argv) > 1  # the owner came back to a work and nothing was left to decide in it
if len(sys.argv) > 1:
    run = sys.argv[1]; name = run.rsplit('-', 1)[0]
    if '/' in run or not (place.RUNS / run / 'project-path').exists(): sys.exit('Такой работы нет.')
    project = os.environ['TALK_PROJECT'] = (place.RUNS / run / 'project-path').read_text(); named()
    inspect_passports(project)
    while (place.RUNS / run / 'question.md').exists() and '-s' not in run:  # the last work of this talk is the one to go on with
        n = int(run.rsplit('-', 1)[1]) + 1; question()
        if (place.RUNS / f'{name}-{n}').exists(): run = f'{name}-{n}'
        else: start(name, n)
else:
    p = git('rev-parse', '--show-toplevel')
    if p.returncode: sys.exit('Это не git-проект. Открой папку проекта и запусти снова.')
    project = os.environ['TALK_PROJECT'] = p.stdout.strip(); named()
    if git('rev-parse', '-q', '--verify', 'HEAD').returncode: sys.exit('В проекте ещё нет ни одного коммита. Сделай первый и запусти снова.')
    if not place.logged_in('claude'): sys.exit('Нет входа в Claude для Shapito: некому работать. Сделай его: shapito login')
    if not place.logged_in('codex'): sys.exit('Нет входа в Codex для Shapito: некому проверять чужую работу. Сделай его: shapito login')
    inspect_passports(project)
    if git('status', '--porcelain').stdout: print('В проекте есть несохранённые в git изменения. Я их не трону, но в работу они не войдут.')
    name = time.strftime('%m%d-%H%M%S'); place.ORDERS.mkdir(parents=True, exist_ok=True)
    talk(order(name, 1)); start(name, 1)
def begin(n):
    global run
    run = n; print(f'Делю на части и планирую. Это около десяти минут, окно можно закрыть. Вернуться к работе: shapito do {run}', flush=True); plan.begin(run, project, os.environ.get('SHPT_CHECKS') == '1')
seen = None
while True:
    R = place.RUNS / run; dag = 'path-' + json.loads((R / 'order.json').read_text())['order']['path']; spec, story = dag == 'path-spec', dag == 'path-story'
    if seen != run and place.state(run, dag) == 'running': print('Работа ещё идёт, жду.', flush=True); wait(run, dag, len(events(run)))
    seen = run; s = place.state(run, dag)
    if (R / 'delivered').exists() and (spec or story):
        n = plan.following(run); print(f'Готово. Результат в ветке {(R / "delivered").read_text()}.' + (' Это требования, кода в ней нет.' if spec else ' Это была последняя часть.' if not n else ''), flush=True)
        if story: remarks(run)
        if not n:
            if story and untouched: broke_later(run)
            sys.exit()
        if (place.RUNS / n / 'order.json').exists(): run = n; continue
        if not yes(ask('Разделить их на части и подготовить первую? Ответь «да» или закрой окно.' if spec else 'Подготовить следующую часть? Ответь «да» или закрой окно.', f'Продолжить потом: shapito do {run}')): sys.exit()
        begin(n); continue
    if (R / 'delivered').exists():
        print(f'Готово. Результат в ветке {(R / "delivered").read_text()}.')
        remarks(run)
        if untouched: broke_later(run)
        sys.exit()
    if s != 'waiting' and story and (R / 'question.md').exists():
        q = (R / 'question.md').read_text().strip(); a = ask(f'\nАгентам нужен твой ответ:\n{q}')
        if not a: continue
        with open(R / 'owner-said.md', 'a') as f: f.write(f'- To the question «{q}» the owner answered: {a}\n')
        (R / 'question.md').unlink(); print('Передал, продолжаю.', flush=True); subprocess.run(['dagu', 'retry', f'--run-id={run}', dag], capture_output=True, start_new_session=True); continue
    if s != 'waiting':
        if (R / 'question.md').exists(): sys.exit(f'Работа вернулась с вопросом. Ответить: shapito do {run}')
        e = [x for x in events(run) if x['event'] == 'end' and x['outcome'] != 'done'][-1:]
        print('Работа остановилась. ' + ('Последнее, что не получилось: ' + str(e[0].get('why') or e[0].get('text', ''))[-900:] if e else 'Её прервали.') + f'\nЗаписи: {R}')
        if story and not (R / 'stories-agreed').exists() and (R / 'nothing-to-show').exists() and (R / 'nothing-to-show').read_text().strip() == 'stories':
            reviews = [x for x in events(run) if x.get('role') == 'acceptor-stories' and x.get('event') == 'end' and x.get('outcome') == 'done']
            if reviews: print('Общий план не принят проверяющим: ' + (reviews[-1].get('owner') or reviews[-1].get('text') or 'Нет решения.')[:1500])
        if not any((R / f).exists() for f in ('review-limit', 'owner-decides')): older(run)
        remarks(run)
        if (R / 'owner-review-hold').exists():
            sys.exit('Твой отказ сохранён. Дальнейшие правки можно начать отдельной задачей.')
        if story and list(place.RUNS.glob(run + '-t*/escalated')):
            if not escalated(run): sys.exit(1)
            print('Продолжаю.', flush=True); subprocess.run(['dagu', 'retry', f'--run-id={run}', dag], capture_output=True, start_new_session=True); continue
        capped = not spec and review.exhausted(R)
        ledger = review.history(R) if capped else []
        if capped and not ledger and not (R / 'verdict').exists():
            sys.exit('Предел приёмок исчерпан. Проверяющий не вернул решения для сохранения версии.')
        idle = [p for p in (R, *sorted(place.RUNS.glob(run + '-t*'))) if p.is_dir() and review.stuck(p)]
        if idle: print('Второй агент несколько раз подряд не смог проверить работу. Без твоего ответа новых попыток не будет.')
        if not yes(ask('Ответь «да», чтобы продолжить с места остановки.')): sys.exit(1)
        for p in idle:
            with open(p / 'journal.jsonl', 'a') as f: f.write(json.dumps({'at': round(time.time(), 2), 'role': 'owner', 'event': 'review-again'}) + '\n')
        print('Продолжаю.', flush=True); stuck = R / 'nothing-to-show'; again = ['--step', (stuck.read_text().strip() if stuck.exists() else '') or ('light' if dag == 'path-light' else 'goalrounds' if spec and not (R / 'goal-agreed').exists() else 'rounds'), '--downstream'] if stuck.exists() else []; stuck.unlink(missing_ok=True)
        if capped: again = ['--step', 'gate', '--downstream']
        if story and s == 'unknown' and not (R / 'begun').exists() and not any(x['event'] == 'start' for x in events(run)): plan.launch(run, os.environ.get('SHPT_CHECKS') == '1'); continue  # cut off before the process began
        if s == 'unknown': sys.exit(f'Запись о ходе этой работы потеряна, продолжить её нельзя. Сделанное цело: {R / "project"}')
        subprocess.run(['dagu', 'retry', f'--run-id={run}', *again, dag], capture_output=True, start_new_session=True); continue
    how = {'accept': '', 'reject': ' вопреки второму агенту'}.get(verdict(run), ' без его решения'); step = 'goal' if spec and not (R / 'goal-agreed').exists() else 'storyplan' if story and (R / 'stories-awaiting').exists() else 'begin' if story and not (R / 'begun').exists() else 'owner'
    say = ('принять' if accepted(run) else 'взять как есть') + ', или напиши, что исправить: будет ещё одна правка и ещё одна проверка' if not spec and review.exhausted(R) else f'принять{how}, или напиши, что не так'
    if spec: paper(run); a = ask('\nЦель верная? Ответь «да», и я напишу требования, или скажи, что не так.' if step == 'goal' else f'\nОтветь «да», чтобы принять{how}, или напиши, что не так.')
    elif story and step == 'storyplan': stories(run); a = ask('\nОбщий план верный? Ответь «да» или скажи, что не так.')
    elif story: part(run); a = ask('\nНачинать? Ответь «да» или скажи, что не так.' if step == 'begin' else f'\nОтветь «да», чтобы {say}.')
    else: told(run); a = ask(f'\nПосмотреть целиком: {R / "project"}\nОтветь «да», чтобы {say}.')
    if not a: continue
    was = len(events(run)); times = sum(e['event'] == 'returned' for e in events(run)); eng = subprocess.Popen(['dagu', 'scheduler'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        p = dagu('human-task', 'complete', dag, '-r', run, '--step', step) if yes(a) else dagu('human-task', 'push-back', dag, '-r', run, '--step', step, '--input', 'why=' + a)
        if p.returncode: sys.exit('Не смог передать ответ: ' + p.stderr[-400:])
        if not yes(a) and step == 'owner' and not spec: was += why_back(run, times + 1)  # a line of ours is not news from the factory
        print('Возвращаю в работу.' if not yes(a) else 'Пишу требования, это несколько минут.' if step == 'goal' else 'Проектирую первую часть.' if step == 'storyplan' else f'Делаю. Окно можно закрыть, вернуться: shapito do {run}' if step == 'begin' else 'Принимаю.', flush=True); wait(run, dag, was)
    finally: eng.terminate(); eng.wait()
