#!/usr/bin/env python3
"""From requirements to work: the analyst cuts them into parts and a part into tasks, the architect designs the part. The agents write drafts,
this program checks that nothing is lost, makes documents of them and gives the tasks to the factory one by one. A part is a run named after its requirements: WORK-s1, WORK-s2...
plan.py RUN cut       exit 0 if the first part still needs a fresh decomposition
plan.py RUN designed  is there a design to stand on; what the judge still held against it goes to the analyst
plan.py RUN planned   is there a plan to show
plan.py RUN build     does the tasks in order, each on top of the one before; goes on where it stopped. Exit 6: a question to the owner"""
import hashlib, json, os, pathlib, re, shutil, subprocess, sys, time, papers, place, tongue, effort, contract
TASKS, READING, DESIGN_WORDS = 8, 30000, 1500
SECTIONS = ['Parts', 'Story', 'Contracts', 'Decisions', 'Rules', 'Trials', 'Left to the coder']
def criteria(spec): return {m[1]: m[0][2:] for m in re.finditer(r'(?m)^- (AC-\d+\.\d+)\b.*$', spec)}
def strings(x): return isinstance(x, list) and all(isinstance(i, str) and i.strip() for i in x)
def words(x): return isinstance(x, str) and bool(x.strip())
# What is never judged by tests alone, whatever the analyst marked: secrets, access and loss of data.
SENSITIVE = re.compile(r'(?i)secret|token|passw|credential|(?<![a-z])keys?(?![a-z])|apikey|auth|(?<![a-z])(log|sign)[ -]?in(?![a-z])|session|cookie|crypt|permission|access|'
                       r'delet|remov|(?<![a-z])drop|destroy|purge|reset|rm -|eras[ei]|wipe|truncat|overwrit|'
                       r'секрет|парол|токен|ключ|доступ|прав[ао](?![а-я])|логин|удал|стир|стер[те]|затир|перезапис|очи[сщ]|уничтож|сброс')
def needs_review(d, x, criteria_of):
    """A simple task is accepted by the checks of the project; a risky one by a reviewer too. `criteria_of` maps an id to its line."""
    mine = [*x['closes'], *x['advances'], *x['keeps']]  # what it must not break is judged too
    said = [x['result'], *(f"{c['do']} {c['see']}" for c in x['check']), *x['touches'], *(criteria_of.get(c, '') for c in mine)]
    agreed = {row['criterion'] for row in d.get('contract', [])}
    # With one new check nobody but the coder would write its test: then somebody else looks.
    return x['risky'] or sum(c['new'] for c in x['check']) == 1 or bool(agreed & set(mine)) or bool(SENSITIVE.search(' '.join(said)))
def check_covers_task(d, x):
    """A suite exit receipt proves exactly its own exit, not free-form checks or output claims."""
    return bool(x['check']) and all(c['do'] == d['check'] and c['see'] == 'exit 0' for c in x['check'])
def switches(x, looked):
    return [f"TESTER={'yes' if x['risky'] or sum(c['new'] for c in x['check']) > 1 else 'no'}", f"REVIEW={'yes' if looked else 'no'}"]
def dos(tasks): return [c['do'] for x in tasks for c in x['check']]
def story_review_error(j):
    report = j.get('report')
    if not words(report): return 'story review needs a concrete report'
    blocker = re.search(r'(?im)^\s*(?:[-*]\s*)?BLOCKER\s*:', report)
    if j.get('verdict') == 'reject' and not blocker:
        return 'a rejected decomposition needs a BLOCKER, not merely a remark'
    if j.get('verdict') == 'accept' and blocker:
        return 'an accepted decomposition cannot report an unresolved BLOCKER'
    return ''
def fenced(d): return '```json\n' + json.dumps(d, ensure_ascii=False, indent=1) + '\n```\n'
class Plan(papers.Papers):
    def __init__(s, run): super().__init__(run); s.work, n = run.rsplit('-s', 1); s.n = int(n)
    def file(s, name): return s.P / papers.folder(s.P, s.work if name in ('spec', 'stories', 'goal', 'context') else s.run) / f'{name}.md'
    def text(s, name): return papers.body(s.file(name))
    def data(s, name): return json.loads(s.text(name).split('```json\n', 1)[1].rsplit('\n```', 1)[0])
    def story(s): return s.data('stories')['stories'][s.n - 1]
    def order(s): return json.loads((s.R / 'order.json').read_text())
    # --- the drafts of the agents ---
    def make(s, stage):
        D = s.drafts(); f = D / (f'{stage}.md' if stage == 'design' else f'{stage}.json'); wrong, d = [], None
        if not f.is_file(): s.close(stage, [f'{papers.DRAFT}/{f.name} is missing'], False)
        if stage != 'design':
            try: d = json.loads(f.read_text())
            except ValueError as e: s.close(stage, [f'{f.name} is not JSON: {e}'], False)
        try: wrong = getattr(s, 'wrong_' + stage)(f.read_text() if d is None else d)
        except (TypeError, KeyError, AttributeError) as e: wrong = [f'{f.name} does not have the shape that was asked for: {type(e).__name__} {e}']
        spec = '@'.join(s.docs(s.work)['spec'][1:]); at = lambda n, w=None: '@'.join(s.docs(w)[n][1:])
        if not wrong and stage == 'stories':
            show = ''.join(f"{i}. **{x['title']}** [{x['id']}, {x['type']}]. {x['why']} ({', '.join(x['criteria'])})\n   {x['beneficiary']}: {x['outcome']}. Проверка: {x['verification']}. Задач: ~{x['estimated_tasks']}; зависимости: {', '.join(x['depends_on']) or 'нет'}.\n" for i, x in enumerate(d['stories'], 1)); wrong = s.write('plan', f'# Части\n\n{show}\n{fenced(d)}', spec, name='stories', work=s.work)
        elif not wrong and stage == 'design': wrong = s.write('design', f.read_text().strip() + '\n', spec, at('stories', s.work))
        elif not wrong:
            show = ''.join(f"{i}. {x['result']} ({', '.join(x['closes'] or x['advances'])})\n" for i, x in enumerate(d['tasks'], 1)) + (('\nЕщё не войдёт:\n' + ''.join(f'- {y}\n' for y in d['later'])) if d['later'] else ''); agreed = contract.text(d.get('contract', []), s.story()['criteria'], dos(d['tasks'])); show += f'\nAcceptance contract:\n{agreed}\n' if agreed else ''; wrong = s.write('plan', f"# Задачи: {s.story()['title']}\n\n{show}\n{fenced(d)}", at('design'), at('stories', s.work), name='tasks')
        if not wrong and stage == 'tasks': (s.R / 'check').write_text(d['check']); (s.R / 'red').write_text(d['red'].strip())
        if not wrong: (s.R / f'made-{stage}').touch()  # said.py takes it away when the owner sends the plan back: what they refused is not shown again as new
        s.close(stage, wrong, stage == 'tasks')
    def wrong_stories(s, d):
        known, L = criteria(s.text('spec')), d['stories']
        if not isinstance(L, list) or not L: return ['there are no stories']
        bad, seen, home = [], set(), []
        for i, x in enumerate(L, 1):
            if not isinstance(x, dict): bad.append(f'story {i}: expected an object'); continue
            ident = x.get('id')
            if not isinstance(ident, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]*', ident) or ident in seen:
                bad.append(f'story {i}: a unique stable id is required')
            if x.get('type') not in ('user_story', 'enabler'):
                bad.append(f'story {i}: type must be user_story or enabler')
            for key in ('title', 'beneficiary', 'outcome', 'verification', 'why'):
                if not words(x.get(key)): bad.append(f'story {i}: {key} is required')
            n = x.get('estimated_tasks')
            if type(n) is not int or not 1 <= n <= TASKS:
                bad.append(f'story {i}: estimated_tasks must be an integer from 1 to {TASKS}')
            deps = x.get('depends_on')
            if not strings(deps):
                bad.append(f'story {i}: depends_on is a list of earlier story ids')
            elif len(deps) != len(set(deps)) or any(dep not in seen for dep in deps):
                bad.append(f'story {i}: dependencies must be unique and precede this story (no missing ids or cycles)')
            if isinstance(ident, str): seen.add(ident)
            cs, ks = x.get('criteria'), x.get('keeps')
            if not strings(cs) or not cs: bad.append(f'story {i}: criteria must be a nonempty list')
            else: home.extend(cs)
            if not strings(ks): bad.append(f'story {i}: keeps is a list')
            else: bad += [f'{c} is not in the requirements' for c in ks if c not in known]
        bad += [f'{c} has no story' for c in known if c not in home] + [f'{c} has {home.count(c)} homes, it needs one' for c in dict.fromkeys(home) if home.count(c) > 1]
        return bad + [f'{c} is not in the requirements' for c in dict.fromkeys(home) if c not in known]
    def wrong_design(s, t):
        have = re.findall(r'(?m)^##[ \t]+(.+?)[ \t]*$', t); n = len(re.sub(r'(?s)```.*?```', '', t).split())
        return [f'missing section: ## {x}' for x in SECTIONS if x not in have] + ([f'{n} words without the diagrams, {DESIGN_WORDS} at most: leave more to the coder'] if n > DESIGN_WORDS else []) + (['write it without a passport, from the title on'] if t.startswith('---') else []) + ([] if tongue.english(t) else ['the design is for the agents: write it in English, words of the product in quotes'])
    def wrong_tasks(s, d):
        known = criteria(s.text('spec')); mine = s.story()['criteria']; L = d['tasks']; bad, seen = [], []
        if not words(d['check']): bad.append('check: one command that checks the whole project')
        if not isinstance(d['red'], str): bad.append('red must be a text, empty if the check passes now')
        if not strings(d['later']) or len(d['later']) > 5: bad.append('later must be a list of at most five sentences for the owner: what this part does not give yet; empty if nothing')
        if not isinstance(d['settled'], str): bad.append('settled must be a text, empty if nobody objected to the design')
        elif not d['settled'].strip() and (s.R / 'notes-acceptor-design.md').exists(): bad.append('the design was objected to: say in settled what comes of the objection, in one or two sentences for the owner')
        if not 1 <= len(L) <= TASKS: bad.append(f'{len(L)} tasks, from 1 to {TASKS} are possible: the story is too big or the tasks are too small')
        for x in L:
            i = x['id']
            if not (words(i) and i not in seen): bad.append(f'{i}: every task needs an id of its own')
            if not (words(x['result']) and strings(x['closes']) and strings(x['advances']) and strings(x['keeps']) and strings(x['touches']) and strings(x['reads']) and isinstance(x['risky'], bool)): bad.append(f'{i}: result is a text, risky is true or false, closes, advances, keeps, touches and reads are lists of texts')
            if not x['check'] or not all(words(c['do']) and words(c['see']) and isinstance(c['new'], bool) for c in x['check']): bad.append(f'{i}: check is a list of do, see and new')
            bad += [f'{i} is after {a}, which does not come before it' for a in x['after'] if a not in seen] + [f'{i}: {c} is not in the requirements' for c in x['closes'] + x['advances'] + x['keeps'] if c not in known] + [f'{i} closes {c}, which belongs to another story' for c in x['closes'] if c in known and c not in mine]
            if not tongue.english(' '.join(f"{c['do']} {c['see']}" for c in x['check'])): bad.append(f'{i}: check is for the agents, write do and see in English, words of the product in quotes; only result is for the owner')
            size = len(json.dumps(x, ensure_ascii=False))
            for r in x['reads']:
                f = s.P / r.split('#')[0].split(':')[0].strip()
                if f.resolve().is_relative_to(s.P.resolve()) and f.is_file(): size += len(f.read_bytes().decode(errors='replace'))
                elif f.resolve().is_relative_to(s.P.resolve()) and not f.exists() and x['after']: pass  # a task before it will make it
                else: bad.append(f'{i} reads {r}, there is no such file')
            if size // 3 > READING: bad.append(f'{i} has about {size // 3} tokens to read, {READING} at most: name less or cut the task')
            seen.append(i)
        bad += contract.wrong(d.get('contract', []), mine)
        home = [c for x in L for c in x['closes']]
        return bad + [f'{c} is closed by no task' for c in mine if c not in home] + [f'{c} is closed by {home.count(c)} tasks, one must do it' for c in dict.fromkeys(home) if home.count(c) > 1]
    # --- between the steps ---
    def needs_stories(s):
        doc = s.docs(s.work).get('stories')
        if not doc or doc[0] != 'accepted': return True
        if s.n != 1 or (s.R / 'stories-agreed').exists(): return False
        # A rejected decomposition is not ready merely because its old document exists.
        verdict = s.R / 'verdict'
        if not (s.R / 'made-stories').exists() or not verdict.exists(): return True
        v = json.loads(verdict.read_text())
        return v.get('verdict') != 'accept' or v.get('version') != s.git('rev-parse', 'HEAD')
    def show_stories(s):
        if s.needs_stories():
            (s.R / 'nothing-to-show').write_text('stories'); sys.exit('there is no new decomposition')
        if s.n == 1 and not (s.R / 'stories-agreed').exists():
            ref = s.git('hash-object', str(s.file('stories')))
            (s.R / 'stories-awaiting').write_text(ref)
    def agree_stories(s):
        if s.n != 1: return
        pending, approved = s.R / 'stories-awaiting', s.R / 'stories-agreed'
        if not pending.exists() and approved.exists(): return
        if not pending.exists() or pending.read_text() != s.git('hash-object', str(s.file('stories'))):
            sys.exit('decomposition changed after it was shown')
        approved.write_text(pending.read_text())
        s.log(role='owner', event='stories-agreed', version=approved.read_text())
        pending.unlink()
    def settle(s, name, back):
        """Is there an accepted document of that name; if not, the rounds before it are to be tried again."""
        v = s.R / 'verdict'; v = json.loads(v.read_text())['verdict'] if v.exists() else ''
        if s.docs().get(name, ' ')[0] != 'accepted' or not (s.R / f'made-{name}').exists() or name == 'tasks' and v != 'accept': (s.R / 'nothing-to-show').write_text(back); sys.exit(f'there is no {name}')
    def designed(s):
        s.settle('design', 'designrounds'); v = json.loads((s.R / 'verdict').read_text())['verdict']; left = s.R / 'notes-acceptor-design.md'; left.unlink(missing_ok=True)
        if v != 'accept': left.write_text((s.R / 'notes').read_text()); s.log(role='shapito', event='design-disputed', verdict=v)  # judged twice at most: the rest is a matter for the tasks and their tests
        for f in ('verdict', 'notes'): (s.R / f).unlink(missing_ok=True)
    def planned(s): s.settle('tasks', 'taskrounds')
    # --- the tasks ---
    def review_scope(s, k=None):
        """The exact criteria already due, not advances or keeps which belong to later tasks/stories."""
        stories = s.data('stories')['stories']
        home = {c: i for i, y in enumerate(stories, 1) for c in y['criteria']}
        if k is None:
            x = s.story()
            required = [*x['criteria'], *(c for c in x['keeps'] if home[c] <= s.n)]
            later = []
        else:
            L = s.data('tasks')['tasks']; x = L[k - 1]
            before = [c for y in L[:k - 1] for c in y['closes']]
            later = [c for c in x['keeps'] if home[c] > s.n or home[c] == s.n and c not in before and c not in x['closes']]
            required = [*x['closes'], *(c for c in x['keeps'] if c not in later)]
        if any(c not in criteria(s.text('spec')) for c in required):
            raise ValueError('the plan names a criterion absent from the requirements')
        return list(dict.fromkeys(required)), later
    def task_checks(s, k):
        """Stable IDs cover the approved task checks without turning them into story ACs."""
        x = s.data('tasks')['tasks'][k - 1]
        return {f"TC-{k}-{i}-{hashlib.sha256(json.dumps([x['id'], c], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]}": c
                for i, c in enumerate(x['check'], 1)}
    def task_order(s, k):
        d = s.data('tasks'); L = d['tasks']; x = L[k - 1]; ac = criteria(s.text('spec')); w = s.order(); o = w['order']; lines = lambda c: '\n'.join('- ' + ac[i] for i in c)
        rel = lambda n: str(s.file(n).relative_to(s.P)); part = lambda head, body: f'\n\n{head}\n{body}' if body else ''
        required, later = Plan.review_scope(s, k)
        checks = Plan.task_checks(s, k)
        t = x['result'] + part('It must hold in full when you are done:', lines(x['closes'])) + part('It moves these forward, they need not hold yet:', lines(x['advances'])) + part('It must not break these:', lines([c for c in x['keeps'] if c not in later and c not in x['closes']])) + part('These come later and need not hold yet, nobody judges them now. Only keep what already holds of them and do not close the way to them:', lines(later))
        t += part('What is checked:', '\n'.join(f"- {'[new] ' if c['new'] else ''}{c['do']} -> {c['see']}" for c in x['check'])) + part('Parts it touches:', ', '.join(x['touches'])) + part('Read first:', '\n'.join('- ' + r for r in x['reads']))
        t += part('Acceptance contract, agreed before the code. For the criteria below it is the whole bar: a failure inside it is a defect, an input outside it is a change of the requirements and no defect of this task, unless it loses data or gives away a secret.', contract.text(d.get('contract', []), [*x['closes'], *(c for c in x['keeps'] if c not in later)], dos(L[:k]), dos(L[k:])))
        t += f"\n\nIt is one task of a bigger work. The design it follows is {rel('design')}, the requirements are {rel('spec')}. Do not change these documents." + part('The owner agreed that this is not there yet, do not build it and do not reject the work for it:', '\n'.join('- ' + y for y in d.get('later', []))) + part('The design was objected to. What the owner was told and agreed to:', d.get('settled', '')) + part('Done before you:', '\n'.join('- ' + y['result'] for y in L[:k - 1])) + part('Done after you by others, leave it to them:', '\n'.join('- ' + y['result'] for y in L[k:]))
        t += part('Mandatory task checks (report evidence under the TC IDs, not invented story criteria):', '\n'.join(f"- {i}: {c['do']} -> {c['see']}" for i, c in checks.items()))
        return {'spec': w['spec'], 'review_scope_version': 1, 'review_criteria': [*required, *checks], 'say': x['result'], 'order': {**{f: o[f] for f in ('for_whom', 'if_wrong', 'importance', 'urgency')}, 'task': t, 'done_when': 'everything under "What is checked" is seen and the check of the project passes', 'check': d['check'], 'path': 'task', 'why': 'a task of ' + s.run, **({'red': d['red']} if k == 1 and d['red'].strip() else {})}}
    def build(s):
        import order as door, review; fake = os.environ.get('FAKE') == '1'
        if not (s.R / 'begun').exists():
            w = s.order(); w['review_scope_version'] = 1; w['review_criteria'] = s.review_scope()[0]
            (s.R / 'order.json').write_text(json.dumps(w, ensure_ascii=False))
            for f in ('verdict', 'notes', 'approved-version'): (s.R / f).unlink(missing_ok=True)
            (s.R / 'begun').touch(); s.log(role='owner', event='begun')
        for k, x in enumerate(s.data('tasks')['tasks'], 1):
            done = s.R / f'built-{k}'
            if done.exists(): continue
            tries = sorted(place.RUNS.glob(f'{s.run}-t{k}-*/order.json'), key=lambda f: int(f.parent.name.rsplit('-', 1)[1])); n = len(tries); sub = f'{s.run}-t{k}-{n}'; S = place.RUNS / sub
            def start(w): return ['start', f'--run-id={sub}', 'path-task', '--', f'RUN={sub}', f'FAKE={int(fake)}', 'TASK=' + door.text(w['order']), f'BASE={s.P}', *switches(x, looked)]
            answered = (S / 'question.md').exists()
            looked = (S / 'reviewed').read_text() == 'yes' if (S / 'reviewed').exists() else True  # a run from before was reviewed
            if not n or answered and not review.counts(S)[0]:
                sub = f'{s.run}-t{k}-{n + 1}'; S = place.RUNS / sub; S.mkdir(parents=True, exist_ok=True); (S / 'project-path').write_text(str(s.P))
                if (s.R / 'owner-said.md').exists(): shutil.copy(s.R / 'owner-said.md', S)
                for f in s.R.glob('plans-task-*'): shutil.copy(f, S / f.name.replace('-task', '', 1))
                effort.inherit(s.R, S); looked = needs_review(s.data('tasks'), x, criteria(s.text('spec'))) or not check_covers_task(s.data('tasks'), x); (S / 'reviewed').write_text('yes' if looked else 'no'); w = s.task_order(k); (S / 'order.json').write_text(json.dumps(w, ensure_ascii=False)); s.log(role='shapito', event='task', task=x['id'], run=sub, review=looked)
                run = start(w)
            else:
                while (now := place.state(sub, 'path-task')) in ('running', 'queued', 'not_started'): time.sleep(2)  # it outlived us
                if answered:
                    mine = (S / 'owner-said.md').read_text() if (S / 'owner-said.md').exists() else ''  # what they said about this task stays
                    (S / 'owner-said.md').write_text(mine + ''.join(l for l in (s.R / 'owner-said.md').read_text().splitlines(True) if l not in mine))
                    (S / 'question.md').unlink()
                stuck = S / 'nothing-to-show'
                step = 'gate' if review.exhausted(S) else ('rounds' if looked or review.history(S) else 'light') if answered or stuck.exists() else None
                run = ['retry', f'--run-id={sub}', *(['--step', step, '--downstream'] if step else []), 'path-task']
                stuck.unlink(missing_ok=True)
                if now == 'unknown': run = start(json.loads((S / 'order.json').read_text()))  # cut off before its process began
            if not (S / 'delivered').exists(): subprocess.run(['dagu', *run], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if (S / 'question.md').exists(): shutil.copy(S / 'question.md', s.R / 'question.md'); s.log(role='shapito', event='end', outcome='asks', task=x['id'], why=(S / 'question.md').read_text()[:600]); sys.exit(6)
            if not (S / 'delivered').exists():
                e = [json.loads(l) for l in open(S / 'journal.jsonl')] if (S / 'journal.jsonl').exists() else []; e = [y for y in e if y['event'] == 'end' and (y['outcome'] != 'done' or y['role'].startswith('acceptor'))]
                open_ = (S / 'escalated').read_text() + ': работа не принята, решать тебе. ' if (S / 'escalated').exists() else ''
                s.log(role='shapito', event='end', outcome='stopped', task=x['id'], why=f"{open_}{x['result']}\n{(e[-1].get('why') or e[-1].get('text', '')) if e else ''}"[:1500]); sys.exit(1)
            b = (S / 'delivered').read_text(); s.git('merge', '-q', '--ff-only', b); done.write_text(s.git('rev-parse', 'HEAD')); s.git('branch', '-q', '-D', b); s.log(role='shapito', event='built', task=x['id'], version=done.read_text()[:7])
def following(run):
    """The next part of these requirements, or None if all are done."""
    if '-s' not in run: return run + '-s1'
    p = Plan(run); return f'{p.work}-s{p.n + 1}' if p.n < len(p.data('stories')['stories']) else None
def begin(run, project, fake=False):
    """A copy of the project with the requirements and all earlier parts, and the process on it. Comes back when a person is needed."""
    work, n = run.rsplit('-s', 1); R = place.RUNS / run; C = R / 'project'; W = place.RUNS / work; g = lambda *a: subprocess.run(['git', '-C', project, *a], capture_output=True, text=True)
    last = 'shapito/' + (work if n == '1' else f'{work}-s{int(n) - 1}'); tip = g('rev-parse', '-q', '--verify', 'refs/heads/' + last).stdout.strip(); head = g('rev-parse', 'HEAD').stdout.strip()
    if not tip or not g('merge-base', '--is-ancestor', tip, 'HEAD').returncode: tip = head  # taken into the owner's branch already: go on from there
    if C.exists() and not (R / 'order.json').exists(): shutil.rmtree(C)  # cut off in the middle of what follows
    R.mkdir(parents=True, exist_ok=True); subprocess.run(['git', 'clone', '-q', '--no-hardlinks', project, C], check=True, capture_output=True); c = lambda *a: subprocess.run(['git', '-C', C, *a], check=True, capture_output=True)
    c('checkout', '-q', '-B', 'work', tip); c('remote', 'remove', 'origin'); c('config', 'user.name', 'factory'); c('config', 'user.email', 'factory@local'); (R / 'base').write_text(tip); (R / 'project-path').write_text(project)
    d = papers.Papers(run).docs(work)
    if d.get('spec', ' ')[0] != 'accepted': shutil.rmtree(R); sys.exit(f'Не нашёл принятых требований ни в ветке {last}, ни в текущей. Верни ветку и запусти снова.')
    o = json.loads((W / 'order.json').read_text())['order']; T = f'Build part {n} of the requirements in {papers.folder(C, work)}/spec.md, no other part. The parts are listed in {papers.folder(C, work)}/stories.md; the design of this one and its tasks are in {papers.folder(C, run)}. Judge and correct only this part. Look at the joints between its tasks, end to end and at what must always hold; a simple task was accepted by the checks alone, so read its change too. What the owner agreed to do without for now is under `later` and `settled` in tasks.md: nobody rejects the work for it. The acceptance contract is under `contract` there: for the criteria it names it is the whole bar.'
    w = {'spec': '@'.join(d['spec'][1:]), 'order': {**{k: o.get(k) or 'not said' for k in ('for_whom', 'if_wrong', 'importance', 'urgency')}, 'task': T, 'done_when': f'every criterion of part {n} holds', 'check': 'not known yet', 'path': 'story', 'why': f'part {n} of accepted requirements'}}
    with open(R / 'journal.jsonl', 'a') as j: j.write(json.dumps({'at': round(time.time(), 2), 'role': 'shapito', 'event': 'order', 'path': 'story', 'spec': w['spec']}) + '\n')
    effort.inherit(W, R); (R / 'order.json').write_text(json.dumps(w, ensure_ascii=False)); launch(run, fake)
def launch(run, fake=False):
    import order as door; R = place.RUNS / run; w = json.loads((R / 'order.json').read_text()); project = (R / 'project-path').read_text(); place.dags()
    with open(place.RUNS / f'{run}.log', 'w') as log: subprocess.run(['dagu', 'start', f'--run-id={run}', 'path-story', '--', f'RUN={run}', f'FAKE={int(fake)}', 'TASK=' + door.text(w['order']), 'BASE=' + project], stdout=log, stderr=log, start_new_session=True)
if __name__ == '__main__':
    run, what = sys.argv[1:3]; p = Plan(run)
    if what == 'cut': sys.exit(not p.needs_stories())
    if what == 'awaiting-stories': sys.exit(not (p.R / 'stories-awaiting').exists())
    {'show-stories': p.show_stories, 'agree-stories': p.agree_stories, 'designed': p.designed, 'planned': p.planned, 'build': p.build}[what]()
