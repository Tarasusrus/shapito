"""What counts as English between the agents, and which missing program makes a check hopeless."""
import pathlib, re, sys
F = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(F)); import tongue
RU = 'Кнопка входа открывает кабинет покупателя. '
for text, ok in ((RU, 0), ('The button says "Войти в кабинет".', 1), ("prints 'Сумма заказа: 10 рублей'", 1), ('He said:\n> хочу магазин чая\nand that is all', 1),
                 ('# Title\n\n> quote\n\n' + RU * 5, 0), ('A 13" screen.\n' + 'The button reads "Сохранить изменения".\n' * 8, 1), ('```\n' + RU + '```\nA fence.', 1), ('x', 1), ('', 1)):
    assert tongue.english(text) == bool(ok), text
ns = {'re': re}; exec(next(l for l in open(F / 'step.py') if l.startswith('def missing')), ns)
for tail, bad in (('sh: 1: pytest: not found', 1), ('check.sh: line 2: pytest: command not found', 1), ("env: 'pytest': No such file or directory", 1), ('sh: 1: ./check.sh: not found', 0)): assert bool(ns['missing'](127, tail)) == bool(bad), tail
print('ok')
