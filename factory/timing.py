"""How long a role and one run of the tests may take, counted from how long the tests of this work really run."""
import json, math, re

CHECKS = ('check-first', 'check', 'check-alone')
LEAST, UNKNOWN, MOST = 300, 900, 1800  # seconds for one run of the tests
MOST_MINUTES = 90


def journal(runs, run):
    try:
        lines = (runs / run / 'journal.jsonl').read_text().split('\n')
    except OSError:
        return
    for line in lines:
        try:
            yield json.loads(line)
        except ValueError:
            continue


HUNG = 'did not end in'  # what step.py says of a check that was cut off: it measured nothing
RECENT = 5  # runs looked at: the longest of them, so that one that failed at once does not shrink the limit


def tests_took(e):
    if e.get('event') == 'stage-timeout':  # at least that long
        return e.get('sec')
    if e.get('event') == 'receipt':
        return e.get('sec') if e.get('stage') == 'tests' else None
    if e.get('event') == 'end' and e.get('role') in CHECKS and e.get('outcome') in ('done', 'check-failed') and HUNG not in str(e.get('why')):
        return e.get('sec')


def measured(runs, run):
    """Seconds the tests took when they last ran: in this work, else in the part or the work it belongs to."""
    part = re.sub(r'-t\d+-\d+$', '', run)
    for name in dict.fromkeys((run, part, re.sub(r'-s\d+$', '', part))):
        took = [t for e in journal(runs, name) if (t := tests_took(e))]
        if took:
            return max(took[-RECENT:])


def limits(runs, run, role, kit):
    """(minutes of the role, seconds of one run of the tests)."""
    took = measured(runs, run)
    stage = UNKNOWN if took is None else min(max(LEAST, int(took * 1.5) + 60), MOST)
    minutes = kit['minutes']
    if kit['program'] == 'command':
        if kit.get('command') == '@check':
            minutes = max(minutes, math.ceil(stage / 60) + 1)
    elif kit.get('stages') and took:
        minutes = max(minutes, minutes + math.ceil(3 * took / 60) - 5)  # a few runs of the tests beside its own work
    # It ran out of time before: the limit was wrong, not the work.
    ends = [e for e in journal(runs, run) if e.get('role') == role and e.get('event') == 'end']
    ran_out = sum(e.get('outcome') == 'broke' and 'were not enough' in str(e.get('why')) for e in ends)
    ran_out += any(HUNG in str(e.get('why')) for e in ends)  # a check that was cut off gets one longer try, it may only be slow
    minutes = min(minutes * 2 ** ran_out, max(MOST_MINUTES, kit['minutes']))
    if kit['program'] != 'command':  # one run of the tests must end while the role still lives
        stage = min(stage, max(int(minutes * 60) - 60, LEAST))
    return minutes, stage
