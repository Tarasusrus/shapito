# Stand-in for the model: replays a plan and records which tools the real CLI offered it.
import http.server, json, os, re
def fill(st, d):  # the plan may name the last receipt it was given
    m = re.findall(r'receipt [\w-]+: ([0-9a-f]{16})', json.dumps(d)); return json.loads(json.dumps(st).replace('@RECEIPT@', m[-1] if m else 'none'))
plan = json.load(open('/job/plan.json')); SEEN = '/out/offered.json'
def sse(evs): return ''.join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in evs).encode()
def claude(d):
    n = sum(1 for m in d['messages'] if isinstance(m['content'], list) for b in m['content'] if b.get('type') == 'tool_result')
    heard(d)
    if d.get('tools'): json.dump([t for t in d['tools'] if 'Placeholder' in t['name']], open('/out/ph.json', 'w'))
    if d.get('tools'): save([t['name'] for t in d['tools']]); asked(d)
    st = plan[n] if d.get('tools') and n < len(plan) else {'say': 'ok'}
    st = fill(st, d)
    if 'say' in st: blk, delta, stop = {'type': 'text', 'text': ''}, {'type': 'text_delta', 'text': st['say']}, 'end_turn'
    else: blk, delta, stop = {'type': 'tool_use', 'id': f'toolu_{n}', 'name': st['tool'], 'input': {}}, {'type': 'input_json_delta', 'partial_json': json.dumps(st['input'])}, 'tool_use'
    return sse([{'type': 'message_start', 'message': {'id': f'msg_{n}', 'type': 'message', 'role': 'assistant', 'model': d['model'], 'content': [], 'stop_reason': None, 'stop_sequence': None, 'usage': {'input_tokens': 100, 'output_tokens': 1}}},
        {'type': 'content_block_start', 'index': 0, 'content_block': blk}, {'type': 'content_block_delta', 'index': 0, 'delta': delta}, {'type': 'content_block_stop', 'index': 0},
        {'type': 'message_delta', 'delta': {'stop_reason': stop, 'stop_sequence': None}, 'usage': {'output_tokens': 10}}, {'type': 'message_stop'}])
def codex(d):
    n = sum(1 for i in d['input'] if i.get('type') in ('function_call_output', 'custom_tool_call_output'))
    names, ns = [], {}
    def walk(ts, space=None):
        for t in ts:
            if t.get('type') == 'namespace' or 'tools' in t: walk(t.get('tools', []), t.get('name'))
            else: x = t.get('name') or t.get('type'); names.append(x); ns[x] = space
    walk(d.get('tools') or [])
    for i in d['input']:
        if i.get('type') == 'additional_tools': walk(i['tools'])
    heard(d); save(names); asked(d); st = plan[n] if n < len(plan) else {'say': 'ok'}
    st = fill(st, d)
    if 'say' in st: it = {'type': 'message', 'id': f'm{n}', 'role': 'assistant', 'status': 'completed', 'content': [{'type': 'output_text', 'text': st['say'], 'annotations': []}]}
    else:
        it = {'type': 'function_call', 'id': f'f{n}', 'call_id': f'c{n}', 'name': st['tool'], 'arguments': json.dumps(st['input']), 'status': 'completed'}
        if ns.get(st['tool']): it['namespace'] = ns[st['tool']]
    r = {'id': f'r{n}', 'object': 'response', 'status': 'completed', 'output': [it], 'usage': {'input_tokens': 100, 'output_tokens': 10, 'total_tokens': 110, 'input_tokens_details': {'cached_tokens': 0}, 'output_tokens_details': {'reasoning_tokens': 0}}}
    return sse([{'type': 'response.created', 'response': {**r, 'status': 'in_progress', 'output': []}}, {'type': 'response.output_item.done', 'output_index': 0, 'item': it}, {'type': 'response.completed', 'response': r}])
def asked(d): json.dump({'model': d['model'], 'depth': (d.get('output_config') or d.get('reasoning') or {}).get('effort')}, open('/out/asked.json', 'w'))
def heard(d):
    s = json.dumps(d.get('system') or [i for i in d.get('input', []) if i.get('role') == 'developer'] or d.get('instructions'), ensure_ascii=False)
    if not os.path.exists('/out/heard.json') or len(s) > os.path.getsize('/out/heard.json'): open('/out/heard.json', 'w').write(s)
def save(n):
    old = json.load(open(SEEN)) if os.path.exists(SEEN) else []
    json.dump(sorted(set(old) | set(n)), open(SEEN, 'w'))
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def do_POST(s):
        d = json.loads(s.rfile.read(int(s.headers.get('content-length', 0))) or b'{}')
        if 'count_tokens' in s.path: o, t = b'{"input_tokens":100}', 'application/json'
        elif 'messages' in s.path and 'messages' in d: o, t = claude(d), 'text/event-stream'
        elif 'responses' in s.path: o, t = codex(d), 'text/event-stream'
        else: o, t = b'{}', 'application/json'
        s.send_response(200); s.send_header('content-type', t); s.send_header('content-length', str(len(o))); s.end_headers(); s.wfile.write(o)
    def do_GET(s): s.send_response(404); s.send_header('content-length', '0'); s.end_headers()
    do_HEAD = do_GET
    def log_message(s, *a): pass
http.server.ThreadingHTTPServer(('127.0.0.1', 18777), H).serve_forever()
