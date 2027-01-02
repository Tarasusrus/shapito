# Runs as root inside the sandbox: starts the agent as an ordinary user, then collects the result.
import json, os, subprocess, sys, time, shutil, depth
job = json.load(open('/job/job.json')); schema = '/job/guest/' + ('review.schema.json' if job.get('code_review') else 'verdict.schema.json'); os.makedirs('/out', exist_ok=True)
if job['program'] != 'command' and not job.get('prompt_passports'):
    sys.exit('no verified prompt passports in the assignment')
A = dict(user=1500, group=1500, extra_groups=[], cwd='/work')
env = {'HOME': '/home/agent', 'PATH': os.environ['PATH'], 'USER': 'agent', 'LANG': 'C.UTF-8', 'PYTHONDONTWRITEBYTECODE': '1', **{k: v for k, v in os.environ.items() if k in ('SSL_CERT_FILE', 'NODE_EXTRA_CA_CERTS', 'REQUESTS_CA_BUNDLE', 'CURL_CA_BUNDLE', 'CODEX_CA_CERTIFICATE')}}
shutil.copytree('/job/src', '/work', dirs_exist_ok=True, symlinks=True)
git = lambda *a, **k: subprocess.run(['git', '-c', 'safe.directory=*', '-c', 'core.hooksPath=/dev/null', '--git-dir=/root/base.git', '--work-tree=/work', *a], capture_output=True, text=True, **k)
def add():
    git('add', '-A'); [git('add', '-f', d) for d in job.get('delivers', []) if os.path.exists('/work/' + d)]  # what a role is there to hand over counts even if the project ignores it
subprocess.run(['git', 'init', '-q', '--bare', '/root/base.git']); add(); git('-c', 'user.name=f', '-c', 'user.email=f@f', 'commit', '-qm', 'base')
os.makedirs('/notes'); subprocess.run(['chown', '-R', '1500:1500', '/work', '/notes'])
if job['fake']:
    srv = subprocess.Popen(['python3', '/job/guest/fake.py'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); time.sleep(.5)
if job['program'] == 'command': cmd = ['sh', '-c', job['command']]
elif job['program'] == 'claude':
    env.update(BASH_MAX_TIMEOUT_MS=str(job['stage_sec'] * 1000 + 30000))  # may be asked for, an ordinary command keeps the short default
    env.update(DISABLE_AUTOUPDATER='1', CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC='1')
    if job['fake']: env.update(ANTHROPIC_BASE_URL='http://127.0.0.1:18777', ANTHROPIC_API_KEY='fake')
    else: env['CLAUDE_CODE_OAUTH_TOKEN'] = os.environ['CLAUDE_CODE_OAUTH_TOKEN']
    cmd = ['claude', '-p', '--output-format', 'stream-json', '--verbose', *depth.claude(job), '--tools', ','.join(n for n in job['native'] if '__' not in n), *(['--mcp-config', json.dumps({'mcpServers': {'bench': {'command': 'python3', 'args': ['/job/guest/mcp.py', 'stage']}}})] if 'mcp__bench__stage' in job['native'] else []), '--strict-mcp-config', '--setting-sources', '', '--disable-slash-commands', '--permission-mode', 'bypassPermissions', '--no-session-persistence', '--system-prompt', job['prompt']] + (['--json-schema', open(schema).read()] if job['judges'] else [])
else:
    os.makedirs('/home/agent/.codex'); prov = 'model_provider = "fake"\n' if job['fake'] else ''
    open('/home/agent/.codex/config.toml', 'w').write(f'''{depth.codex(job)}{prov}web_search = "disabled"
model_catalog_json = "/job/guest/catalog.json"
developer_instructions = {json.dumps(job['prompt'])}
[model_providers.fake]
name = "fake"
base_url = "http://127.0.0.1:18777/v1"
wire_api = "responses"
[mcp_servers.bench]
command = "python3"
args = ["/job/guest/mcp.py", "{','.join(job['native'])}"]
required = true
tool_timeout_sec = {job['stage_sec'] + 30}
[agents]
enabled = false
[features]
''' + ''.join(f'{f} = false\n' for f in 'shell_tool apps remote_plugin view_image image_generation plugins browser_use computer_use goals unified_exec skill_mcp_dependency_install'.split()))
    if not job['fake']: open('/home/agent/.codex/auth.json', 'w').write(json.dumps(json.loads(open('/job/auth.json').read().replace('@TOKEN@', os.environ['CODEX_TOKEN']))))
    subprocess.run(['chown', '-R', '1500:1500', '/home/agent/.codex'])
    cmd = ['codex', '-c', 'cli_auth_credentials_store="file"', 'exec', '--json', '--skip-git-repo-check', '--ephemeral', '--dangerously-bypass-approvals-and-sandbox'] + (['--output-schema', schema] if job['judges'] else []) + ['-']
os.chmod('/out', 0o700); sys.stdout.flush(); sys.path.insert(0, '/job/guest')
import stage, threading
base = stage.tree()
if job['stages']:
    open('/usr/local/bin/stage', 'w').write('#!/bin/sh\nexec python3 /job/guest/stage.py "$@"\n'); os.chmod('/usr/local/bin/stage', 0o755)
    threading.Thread(target=stage.serve, args=(job['stages'],), daemon=True).start(); time.sleep(.1)
rc = subprocess.run(cmd, input=job['task'], text=True, env=env, **A).returncode  # its output goes straight to the recorder outside
subprocess.run(['pkill', '-9', '-u', '1500'])
add(); raw = subprocess.run(['git', '-c', 'safe.directory=*', '-c', 'core.hooksPath=/dev/null', '--git-dir=/root/base.git', '--work-tree=/work', 'diff', '--cached', '--name-status', '-z', '--no-renames'], capture_output=True).stdout.decode(errors='surrogateescape').split('\0')[:-1]
names, gone = raw[1::2], [f for s, f in zip(raw[::2], raw[1::2]) if s == 'D']
open('/out/patch', 'wb').write(subprocess.run(['git', '-c', 'safe.directory=*', '-c', 'core.hooksPath=/dev/null', '--git-dir=/root/base.git', '--work-tree=/work', 'diff', '--cached', '--binary', '--no-renames'], capture_output=True).stdout)  # bytes: line ends and encodings are not ours
import glob
own = ('question.md', 'old-tests.md')  # these go to the factory by their names, the rest is one text
for f in own:
    p = '/notes/' + f
    if os.path.isfile(p) and not os.path.islink(p) and (t := open(p, errors='replace').read(4000)).strip(): open('/out/' + f, 'w').write(t)
n = [open(f, errors='replace').read()[:20000] for f in sorted(glob.glob('/notes/*.md')) if os.path.basename(f) not in own and os.path.isfile(f) and not os.path.islink(f)]
if n: open('/out/notes.md', 'w').write('\n\n'.join(n))
json.dump({'rc': rc, 'files': names, 'deleted': gone, 'tree': stage.tree(), 'base': base}, open('/out/end.json', 'w'))
if job['fake']: srv.kill()
