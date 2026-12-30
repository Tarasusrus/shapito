#!/usr/bin/env python3
"""The agent of the conversation before the factory: turns on stdin, one JSON on stdout. No tools, no files, not the owner's own login."""
import json, os, pathlib, subprocess, sys, tempfile, place
from prompt import BadPrompt, Sources
F = pathlib.Path(__file__).resolve().parent; S = {'type': 'string'}
O = ['task', 'for_whom', 'done_when', 'check', 'if_wrong', 'importance', 'urgency', 'path', 'why']
schema = {'type': 'object', 'additionalProperties': False, 'properties': {'ask': S, 'say': S, 'order': {'type': 'object', 'additionalProperties': False, 'required': O,
    'properties': {**{k: S for k in O + ['lowered', 'red']}, 'path': {'enum': ['spec', 'strict', 'normal', 'light']}, 'stakes': {'enum': ['strict', 'normal', 'light']}}}}}
try:
    prompt = Sources().read(F / 'understand.md')
except BadPrompt as e:
    sys.exit(str(e))
turns = json.load(sys.stdin)['turns']; P = os.environ.get('TALK_PROJECT')
request = 'The conversation so far:\n' + json.dumps(turns, ensure_ascii=False, indent=1)
if P:  # so as not to ask what the project answers
    git = lambda *a: subprocess.run(['git', '-C', P, *a], capture_output=True, text=True).stdout
    request += '\n\n# The project\n\nFiles:\n' + git('ls-files')[:6000] + '\n\nREADME:\n' + git('show', 'HEAD:README.md')[:5000]
tok = place.claude_token()
with tempfile.TemporaryDirectory() as d:
    env = {'PATH': os.environ['PATH'], 'HOME': d, 'CLAUDE_CONFIG_DIR': d, 'CLAUDE_CODE_OAUTH_TOKEN': tok, 'DISABLE_AUTOUPDATER': '1', 'CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC': '1'}
    p = subprocess.run(['claude', '-p', '--output-format', 'json', '--model', os.environ.get('TALK_MODEL', 'claude-opus-5-6'), '--tools', '', '--strict-mcp-config', '--setting-sources', '', '--disable-slash-commands',
        '--no-session-persistence', '--system-prompt', prompt, '--json-schema', json.dumps(schema)], input=request, capture_output=True, text=True, cwd=d, env=env, timeout=180)
if p.returncode: sys.exit(p.stdout[-300:] + p.stderr[-300:])
r = json.loads(p.stdout); a = r.get('structured_output') or json.loads(r['result'])
for k in ('lowered', 'red'):
    if not a.get('order', {}).get(k, 'x').strip(): del a['order'][k]
if a.get('order', {}).get('path') != 'spec': a.get('order', {}).pop('stakes', None)  # the path says it itself
print(json.dumps({k: v for k, v in a.items() if v}, ensure_ascii=False))
