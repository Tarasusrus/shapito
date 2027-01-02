"""The acceptance contract: its form, what the agents get of it and what the owner sees."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import contract
import plan

ROW = dict(criterion='AC-1.1', invariant='A secret never changes the output.', inputs=['registered secrets up to 1 MiB'],
           outside=['secrets nobody registered'], failure='Unknown format: the field is left out.',
           verify=['Plant a key', 'Fuzz it'], promise='Записанные ключи не попадут в вывод.', excluded='ключи, которые никто не записал')


class Stub:
    """As much of a plan as the order of a task reads."""
    n = 1
    P = Path('/p')

    def __init__(self, rows):
        task = dict(id='t1', result='Keys are hidden.', closes=['AC-1.1'], advances=[], keeps=[], risky=False, touches=[], reads=[],
                    check=[dict(do='Plant a key', see='it is not shown', new=True)])
        self.plan = dict(tasks=[task], check='true', red='', later=[], settled='', **({} if rows is None else {'contract': rows}))
        self.run = 'w-s1'

    def data(self, name):
        return self.plan if name == 'tasks' else {'stories': [{'criteria': ['AC-1.1']}]}

    def text(self, name):
        return '- AC-1.1 WHEN any key THEN it is not shown\n'

    def file(self, name):
        return self.P / f'{name}.md'

    def order(self):
        return {'spec': 'S@1', 'order': dict.fromkeys(('for_whom', 'if_wrong', 'importance', 'urgency'), 'x')}


class ContractTests(unittest.TestCase):
    def test_form(self):
        self.assertEqual(contract.wrong([ROW], ['AC-1.1']), [])
        self.assertEqual(contract.wrong([], ['AC-1.1']), [])
        self.assertTrue(contract.wrong([{**ROW, 'excluded': ''}], ['AC-1.1']))
        for rows, mine in (({}, ['AC-1.1']), ([{**ROW, 'invariant': ''}], ['AC-1.1']), ([{**ROW, 'inputs': []}], ['AC-1.1']),
                           ([{k: v for k, v in ROW.items() if k != 'promise'}], ['AC-1.1']), (['x'], ['AC-1.1']),
                           ([ROW], ['AC-1.2']), ([ROW, ROW], ['AC-1.1']), ([{**ROW, 'failure': 'Пропустить поле целиком и назвать.'}], ['AC-1.1'])):
            self.assertTrue(contract.wrong(rows, mine), rows)

    def test_the_task_carries_the_contract_and_names_what_is_not_checked(self):
        told = plan.Plan.task_order(Stub([ROW]), 1)['order']['task']
        for words in ('it is the whole bar', 'registered secrets up to 1 MiB', 'secrets nobody registered',
                      'Checked by: Plant a key; Fuzz it (NOT CHECKED'):
            self.assertIn(words, told)
        self.assertNotIn('Записанные ключи', told)

    def test_plans_without_a_contract_are_as_before(self):
        for rows in (None, [], [{**ROW, 'criterion': 'AC-1.9'}]):
            self.assertNotIn('Acceptance contract', plan.Plan.task_order(Stub(rows), 1)['order']['task'])

    def test_owner_reads_the_promise_what_is_left_out_and_what_nothing_checks(self):
        said = contract.for_owner([ROW], ['Plant a key'])
        for words in ('Записанные ключи не попадут', 'Не входит: ключи', '1 из 2'):
            self.assertIn(words, said)
        self.assertIn('Ничем отдельно не проверяется', contract.for_owner([{**ROW, 'verify': []}], []))

    def test_a_criterion_not_due_yet_is_not_judged_and_a_later_check_is_named(self):
        stub = Stub([ROW]); first = stub.plan['tasks'][0]
        stub.plan['tasks'] = [{**first, 'closes': [], 'advances': ['AC-1.1'], 'check': []},
                              {**first, 'id': 't2', 'check': [dict(do='Fuzz it', see='nothing leaks', new=True)]}]
        self.assertNotIn('Acceptance contract', plan.Plan.task_order(stub, 1)['order']['task'])
        stub.plan['tasks'][0]['closes'] = ['AC-1.1']
        self.assertIn('Fuzz it (not run yet', plan.Plan.task_order(stub, 1)['order']['task'])


if __name__ == '__main__':
    unittest.main()
