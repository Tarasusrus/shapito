"""Reads the record of a run: calls, usage, last words. Works on a run that is still going or was cut off."""
import fcntl, json, pathlib, sys
def events(d):
    for l in open(pathlib.Path(d) / 'events.jsonl', encoding='utf-8'):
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
def read(d):
    calls, ids, text, final, seen, raw, form, lim = [], {}, '', None, {}, [], None, None
    def tok(u): return {'in': u.get('input_tokens', 0) + u.get('cache_read_input_tokens', 0) + u.get('cache_creation_input_tokens', 0), 'out': u.get('output_tokens', 0)}
    for ev in events(d):
        if ev['event'] != 'output' or ev['from'] != 'program': continue
        raw.append(ev['line'])
        try: e = json.loads(ev['line'])
        except ValueError: continue
        if not isinstance(e, dict): continue
        k = e.get('type')
        if k == 'assistant':
            m = e['message']; seen[m['id']] = tok(m.get('usage') or {})
            for b in m['content']:
                if b['type'] == 'tool_use': ids[b['id']] = len(calls); calls.append({'at': ev['at'], 'tool': b['name'], 'input': b['input'], 'ok': None})
        elif k == 'user' and isinstance(e['message']['content'], list):
            for b in e['message']['content']:
                if b.get('type') == 'tool_result' and b['tool_use_id'] in ids: calls[ids[b['tool_use_id']]]['ok'] = not b.get('is_error', False)
        elif k == 'result': form = e.get('structured_output'); text, final = e.get('result', ''), tok(e['usage'])
        elif k == 'rate_limit_event': lim = [{'used': round(w['utilization'] * 100), 'window_min': {'five_hour': 300, 'seven_day': 10080}.get(n), 'resets_at': w['resetsAt']} for n, w in (e['rate_limit_info'].get('unifiedWindows') or {}).items() if 'utilization' in w] or lim
        elif k in ('item.started', 'item.completed'):
            i = e['item']
            if i['type'] == 'agent_message': text = i['text']
            elif i['type'] == 'mcp_tool_call':
                if i['id'] not in ids: ids[i['id']] = len(calls); calls.append({'at': ev['at'], 'tool': i['tool'], 'input': i.get('arguments'), 'ok': None})
                if k == 'item.completed': calls[ids[i['id']]]['ok'] = i['status'] == 'completed' and not i.get('error')
        elif k == 'turn.completed': final = {'in': e['usage']['input_tokens'], 'out': e['usage']['output_tokens']}
    # Without a final count: what the messages said so far, a lower bound. Codex says nothing before the end.
    usage = {**final, 'final': True} if final else {'in': sum(u['in'] for u in seen.values()), 'out': sum(u['out'] for u in seen.values()), 'final': False}
    return {'calls': calls, 'usage': usage, 'text': text, 'raw': raw, 'form': form, 'limits': lim}
if __name__ == '__main__':
    for d in sys.argv[1:]:
        t = read(d); print(pathlib.Path(d).name, state(d), t['usage']); [print('  ', c['at'][11:19], c['tool'], c['ok'], json.dumps(c['input'], ensure_ascii=False)[:90]) for c in t['calls']]
