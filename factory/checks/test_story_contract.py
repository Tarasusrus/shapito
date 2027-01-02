#!/usr/bin/env python3
"""Deterministic portion of epic decomposition evals. Semantic meaning is judged independently."""
import copy
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from plan import Plan, story_review_error

class Spec:
    def text(self, name):
        assert name == 'spec'
        return '\n'.join(f'- AC-1.{i} A measurable requirement {i}' for i in range(1, 4))

def fixture(name):
    f = pathlib.Path(__file__).parent / 'plans' / (name + '.json')
    return json.loads(json.loads(f.read_text())[0]['input']['content'])

def validate(d):
    return Plan.wrong_stories(Spec(), d)

good = fixture('stories-good')
enabler = fixture('stories-enabler')
assert not validate(good), validate(good)
assert not validate(enabler), validate(enabler)
# The structural checker intentionally does not claim it can detect meaning.
assert not validate(fixture('stories-fragmented'))
for mutate, expected in [
    (lambda x: x['stories'][0].pop('beneficiary'), 'beneficiary'),
    (lambda x: x['stories'][0].update(type='task'), 'type'),
    (lambda x: x['stories'][0].update(estimated_tasks=True), 'estimated_tasks'),
    (lambda x: x['stories'][0].update(estimated_tasks=9), 'estimated_tasks'),
    (lambda x: x['stories'][1].update(id='S1'), 'unique stable id'),
    (lambda x: x['stories'][0].update(depends_on=['S2']), 'dependencies'),
    (lambda x: x['stories'][1].update(depends_on=['UNKNOWN']), 'dependencies'),
    (lambda x: x['stories'][1].update(depends_on=['S1','S1']), 'dependencies'),
    (lambda x: x['stories'][0].update(criteria=['AC-1.1']), 'AC-1.2 has no story'),
    (lambda x: x['stories'][1].update(criteria=['AC-1.1','AC-1.3']), 'AC-1.1 has 2 homes'),
    (lambda x: x['stories'][1].update(keeps=['AC-9.9']), 'not in the requirements'),
    (lambda x: x['stories'][1].update(verification=' '), 'verification'),
]:
    candidate = copy.deepcopy(good)
    mutate(candidate)
    assert expected in ' '.join(validate(candidate)), (expected,validate(candidate))
assert not story_review_error({'verdict':'accept','report':'REMARK: optional improvement'})
assert not story_review_error({'verdict':'reject','report':'BLOCKER: S1 violates AC-1.2 in an ordinary scenario'})
assert story_review_error({'verdict':'reject','report':'REMARK: shorter title'})
assert story_review_error({'verdict':'accept','report':'BLOCKER: does not work'})
assert story_review_error({'verdict':'undecided','report':''})
print('ok   deterministic story contract: 20 cases including enablers, AC mapping and verdict/blocker consistency')
