"""Which sets of checks does a change concern? touched.py [REF] : prints their names, one a line, and says on stderr which file asked for which.
The change is everything that differs from the last common version with REF (origin/main), committed or not. The links are in touched.json:
the longest beginning of a path wins, a file nobody knows asks for all."""
import json, pathlib, subprocess, sys
C = pathlib.Path(__file__).resolve().parent; TOP = C.parent.parent; T = json.loads((C / 'touched.json').read_text())
def flat(names): return [y for x in names for y in (flat(T['groups'][x]) if x in T['groups'] else [x])]
def sets(path):
    """The sets of a file; None if nobody knows it."""
    known = {**T['files'], **{x: [] for x in T['unchecked'] + T['words']}}
    best = max((x for x in known if path.startswith(x)), key=len, default=None)
    return None if best is None else list(dict.fromkeys(flat(known[best])))
def changed(ref):
    git = lambda *a: subprocess.run(['git', '-C', TOP, *a], capture_output=True, text=True, check=True).stdout
    base = git('merge-base', ref, 'HEAD').strip()
    return sorted({x for x in (git('diff', '--name-only', '--no-renames', '-z', base) + git('ls-files', '--others', '--exclude-standard', '-z')).split('\0') if x})
def choose(files):
    """The names in order, 'all' if a file is unknown, and a line about each file."""
    names, told = [], []
    for f in files:
        s = sets(f); names += ['all'] if s is None else s
        told.append(f'{f}: ' + ('unknown, so everything' if s is None else ' '.join(s) or ('NO SET CHECKS IT' if any(f.startswith(x) for x in T['unchecked']) else 'nothing to run')))
    return (['all'] if 'all' in names else list(dict.fromkeys(names))), told
if __name__ == '__main__':
    try: names, told = choose(changed(sys.argv[1] if len(sys.argv) > 1 else 'origin/main'))
    except subprocess.CalledProcessError as e: names, told = ['all'], ['cannot see what has changed, so everything: ' + e.stderr.strip()]
    print('\n'.join(told or ['nothing has changed']), file=sys.stderr); print('\n'.join(names))
