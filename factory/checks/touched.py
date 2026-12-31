"""Which sets of checks does a change concern? touched.py [REF] : prints their names, one a line, and says on stderr which file asked for which.
The change is everything that differs from the last common version with REF (origin/main), committed or not. The links are in touched.json:
the longest beginning of a path wins, a file nobody knows asks for all. In run.sh a set that was added or changed asks only for itself. `choice` goes with every other set."""
import json, pathlib, re, subprocess, sys
C = pathlib.Path(__file__).resolve().parent; TOP = C.parent.parent; T = json.loads((C / 'touched.json').read_text())
def flat(names): return [y for x in names for y in (flat(T['groups'][x]) if x in T['groups'] else [x])]
def sets(path):
    """The sets of a file; None if nobody knows it."""
    known = {**T['files'], **{x: [] for x in T['unchecked'] + T['words']}}
    best = max((x for x in known if path.startswith(x)), key=len, default=None)
    return None if best is None else list(dict.fromkeys(flat(known[best])))
RUN = 'factory/checks/run.sh'; SET = re.compile(r'\bone ([a-z][a-z0-9-]*) ([^;]*);')
def git(*a): return subprocess.run(['git', '-C', TOP, *a], capture_output=True, text=True, check=True).stdout
def listed(old, new):
    """The sets whose own line in run.sh differs; None if anything else in it does, because every set stands on that."""
    rest = lambda text: [l.split() for l in SET.sub('', text).splitlines() if l.strip()]
    lines = lambda text, n: [(m[2], rest(text[:m.start()])) for m in SET.finditer(text) if m[1] == n]  # with what stands before it: a moved set has changed
    return ['choice', *(n for n in dict(SET.findall(new)) if lines(old, n) != lines(new, n))] if rest(old) == rest(new) else None  # choice: is the table still true?
def changed(ref):
    base = git('merge-base', ref, 'HEAD').strip()
    return sorted({x for x in (git('diff', '--name-only', '--no-renames', '-z', base) + git('ls-files', '--others', '--exclude-standard', '-z')).split('\0') if x})
def choose(files, own=None):
    """The names in order, 'all' if a file is unknown, and a line about each file. OWN: what run.sh asks for, if only its list has changed."""
    names, told = [], []
    for f in files:
        s = own if f == RUN and own is not None else sets(f); names += ['all'] if s is None else s
        told.append(f'{f}: ' + ('unknown, so everything' if s is None else ' '.join(s) or ('NO SET CHECKS IT' if any(f.startswith(x) for x in T['unchecked']) else 'nothing to run')))
    # choice takes a second and says whether the table still knows what the scenarios stand on: any change of them may make it wrong
    return (['all'] if 'all' in names else list(dict.fromkeys(['choice', *names] if names else []))), told
if __name__ == '__main__':
    try:
        ref = sys.argv[1] if len(sys.argv) > 1 else 'origin/main'; files = changed(ref)
        own = listed(git('show', git('merge-base', ref, 'HEAD').strip() + ':' + RUN), (TOP / RUN).read_text()) if RUN in files else None
        names, told = choose(files, own)
    except (OSError, subprocess.CalledProcessError) as e: names, told = ['all'], ['cannot see what has changed, so everything: ' + (getattr(e, 'stderr', '') or str(e)).strip()]
    print('\n'.join(told or ['nothing has changed']), file=sys.stderr); print('\n'.join(names))
