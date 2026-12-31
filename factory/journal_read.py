"""Reads the record of a run: calls, usage, last words. Works on a run that is still going or was cut off."""
import fcntl, json, pathlib, sys
def events(d):
    with open(pathlib.Path(d) / 'events.jsonl', encoding='utf-8') as f:
        for l in f:
            try: yield json.loads(l)
            except ValueError: pass  # a line cut off by a crash
def state(d):
    d = pathlib.Path(d); ev = [e for e in events(d) if e['from'] == 'factory'] if (d / 'events.jsonl').exists() else []
    if any(e['event'] == 'end' for e in ev): return 'ended'
    try:
        with open(d / 'alive') as f: fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return 'lost'
    except FileNotFoundError: return 'lost'
    except BlockingIOError: return 'running'
def named(u, **where):
    """The kinds of tokens the program told apart. What it did not name stays out: unknown is not zero."""
    return {k: u[f] for k, f in where.items() if isinstance(u.get(f), int)}
def total(e):
    """What a program says about the whole run in its last event, or None. `in` holds everything it read, `cached` and `cache_written` are parts of it; `reasoning` is a part of `out`."""
    if e.get('type') == 'result':
        u = e['usage']; return {**claude(u), **named(u.get('output_tokens_details') or {}, reasoning='thinking_tokens'), 'final': True}
    if e.get('type') == 'turn.completed':
        u = e['usage']; return {'in': u['input_tokens'], 'out': u['output_tokens'], **named(u, cached='cached_input_tokens', cache_written='cache_write_input_tokens', reasoning='reasoning_output_tokens'), 'final': True}
def who(e):
    """The model and the version as the program itself names them; Codex names neither."""
    return {k: e[f] for k, f in (('named', 'model'), ('program_version', 'claude_code_version')) if e.get(f)} if (e.get('type'), e.get('subtype')) == ('system', 'init') else {}
def spent(d):
    """The same from the record of a finished run, for journals from before these fields. Reads only the lines that can say it."""
    found = {}
    with open(pathlib.Path(d) / 'events.jsonl', encoding='utf-8') as f:
        for l in f:
            if not any(x in l for x in ('init', 'result', 'turn.completed')): continue
            try: ev = json.loads(l); e = json.loads(ev['line']) if (ev.get('event'), ev.get('from')) == ('output', 'program') else None
            except (ValueError, KeyError): continue
            if isinstance(e, dict):
                found.update(who(e))
                if u := total(e): found['usage'] = u
    return found
def cause(events, role):
    """Why a role starts now: `first`, `retry` when its last run gave no answer, `again` when it gave one and there is more to do."""
    last = max((i for i, e in enumerate(events) if e.get('role') == role and e.get('event') == 'start'), default=None)
    if last is None: return 'first'
    answer = next((e for e in events[last + 1:] if e.get('role') == role and (e.get('event') == 'lost' or e.get('event') == 'end' and e.get('outcome') not in ('refused', 'review-limit'))), {})  # those two are said before a start
    return 'retry' if answer.get('event') != 'end' or answer.get('outcome') == 'broke' else 'again'
def claude(u): return {**tok(u), **named(u, cached='cache_read_input_tokens', cache_written='cache_creation_input_tokens')}
def tok(u): return {'in': u.get('input_tokens', 0) + u.get('cache_read_input_tokens', 0) + u.get('cache_creation_input_tokens', 0), 'out': u.get('output_tokens', 0)}
def read(d):
    calls, ids, text, final, seen, raw, form, lim, told = [], {}, '', None, {}, [], None, None, {}
    for ev in events(d):
        if ev['event'] != 'output' or ev['from'] != 'program': continue
        raw.append(ev['line'])
        try: e = json.loads(ev['line'])
        except ValueError: continue
        if not isinstance(e, dict): continue
        k = e.get('type'); final = total(e) or final; told.update(who(e))
        if k == 'assistant':
            m = e['message']; seen[m['id']] = claude(m.get('usage') or {})
            for b in m['content']:
                if b['type'] == 'tool_use': ids[b['id']] = len(calls); calls.append({'at': ev['at'], 'tool': b['name'], 'input': b['input'], 'ok': None})
        elif k == 'user' and isinstance(e['message']['content'], list):
            for b in e['message']['content']:
                if b.get('type') == 'tool_result' and b['tool_use_id'] in ids: calls[ids[b['tool_use_id']]]['ok'] = not b.get('is_error', False)
        elif k == 'result': form = e.get('structured_output'); text = e.get('result', '')
        elif k == 'rate_limit_event': lim = [{'used': round(w['utilization'] * 100), 'window_min': {'five_hour': 300, 'seven_day': 10080}.get(n), 'resets_at': w['resetsAt']} for n, w in (e['rate_limit_info'].get('unifiedWindows') or {}).items() if 'utilization' in w] or lim
        elif k in ('item.started', 'item.completed'):
            i = e['item']
            if i['type'] == 'agent_message': text = i['text']
            elif i['type'] == 'mcp_tool_call':
                if i['id'] not in ids: ids[i['id']] = len(calls); calls.append({'at': ev['at'], 'tool': i['tool'], 'input': i.get('arguments'), 'ok': None})
                if k == 'item.completed': calls[ids[i['id']]]['ok'] = i['status'] == 'completed' and not i.get('error')
    # Without a final count: what the messages said so far, a lower bound. Codex says nothing before the end.
    usage = final if final else {**{k: sum(u.get(k, 0) for u in seen.values()) for k in dict.fromkeys(['in', 'out', *(k for u in seen.values() for k in u)])}, 'final': False}
    return {'calls': calls, 'usage': usage, 'text': text, 'raw': raw, 'form': form, 'limits': lim, 'spent': {**told, 'usage': usage}}
if __name__ == '__main__':
    for d in sys.argv[1:]:
        t = read(d); print(pathlib.Path(d).name, state(d), t['usage']); [print('  ', c['at'][11:19], c['tool'], c['ok'], json.dumps(c['input'], ensure_ascii=False)[:90]) for c in t['calls']]
