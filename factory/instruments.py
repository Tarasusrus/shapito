"""Which instruments a role must use on a path. The instruments are a package of their own (../instruments), the strategy says who needs which."""
import json, os, pathlib, re, place
class Bad(Exception): pass
def load(path, read_source=pathlib.Path.read_text):
    try: d = json.loads(read_source(path))
    except (OSError, ValueError) as e: raise Bad(f'{path.name}: {e}')
    if not isinstance(d, dict): raise Bad(f'{path.name}: not an object')
    return d
def folder(name):
    if not isinstance(name, str) or not re.fullmatch(r'[a-z0-9][a-z0-9-]*', name): raise Bad(f'not a name of an instrument: {name}')
    d = place.F.parent / 'instruments' / name; c = place.F / 'checks/instruments' / name
    return c if not d.exists() and os.environ.get('SHPT_CHECKS') == '1' else d
def of(role, path, strategy=None, read_source=pathlib.Path.read_text):
    """name -> {what, run, must, folder}, in the order of the strategy."""
    s = load(pathlib.Path(strategy or place.F / 'strategy.json')); out = {}
    for p, roles in s.items():  # a slip of the pen must not switch an instrument off
        if p != '*' and not (place.F / f'dags/path-{p}.yaml').exists(): raise Bad(f'strategy: there is no path {p}')
        for r in roles if isinstance(roles, dict) else ():
            if not re.fullmatch(r'[a-z0-9-]+', r) or not place.find('roles', f'{r}.json').exists(): raise Bad(f'strategy: there is no role {r}')
    for p in dict.fromkeys(('*', path)):
        roles = s.get(p, {})
        if not isinstance(roles, dict) or not isinstance(roles.get(role, []), list): raise Bad(f'strategy: {p} must be role -> [instruments]')
        for name in roles.get(role, []):
            d = folder(name); i = load(d / 'instrument.json', read_source)
            if set(i) != {'what', 'run', 'must'} or not all(isinstance(v, str) and v.strip() for v in i.values()) or i['must'] not in ('pass', 'any'): raise Bad(f'instrument {name}: needs what, run and must (pass or any)')
            out[name] = {**i, 'run': i['run'].replace('@HERE@', f'/job/instruments/{name}'), 'folder': d}
    return out
def told(have):
    return '# Instruments\n\nYou must use each of these on the finished work, with the tool `stage` and the name of the instrument. Each run gives a receipt; name every receipt in your final message. A receipt is good only for the files it saw: if you or the instrument changed anything, run it again. Without them the work is refused.\n\n' + '\n'.join(f"- `{n}`: {i['what']}" + (' It must pass.' if i['must'] == 'pass' else '') for n, i in have.items())
