"""rules.py: каждый тест назван по ошибке, которую ловит."""
import json
import pathlib
import subprocess
import sys
import tempfile

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "rules.py"
FIELDS = ("tools", "delivers", "must_not_touch", "must_call", "minutes", "judges", "stages")
FULL = {
    "program": "claude", "model": "m", "practices": [], "reads_notes": True, "reads_from": ["x"],
    "instruction": "worker.md", "here": "First line.\nSecond line.",
    "tools": ["read", "run"], "delivers": ["docs/"], "must_not_touch": ["test_"],
    "must_call": ["run"], "minutes": 10, "judges": True,
    "stages": {"tests": {"run": "true", "must": "pass"}},
}


def attempt(held=True):
    return {"role": "worker", "tried": "tries it", "held": held}


def run(roles, breach):
    """Значение-строка пишется в файл как есть, breach=None - файла нет."""
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "roles").mkdir()
        files = {f"roles/{name}.json": value for name, value in roles.items()}
        if breach is not None:
            files["breach.json"] = breach
        for name, value in files.items():
            text = value if isinstance(value, str) else json.dumps(value)
            (root / name).write_text(text, encoding="utf-8")
        return subprocess.run([sys.executable, str(SCRIPT), "."], cwd=tmp,
                              capture_output=True, encoding="utf-8")


def report(roles, breach):
    done = run(roles, breach)
    assert done.returncode == 0, done.stderr
    held, rest = done.stdout.split("## Не доказано")
    unproven, request = rest.split("## Только просьба")
    assert "## Держит программа" in held
    return held, unproven, request


def rows(section):
    """Строки таблицы без заголовка и разделителя, разбитые на ячейки."""
    lines = [line for line in section.splitlines() if line.startswith("|")]
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in lines[2:]]


def row_of(section, field):
    return [row for row in rows(section) if f"`{field}`" in row[2]]


def test_unproven_restriction_is_shown_as_held():
    breach = {field: attempt() for field in FIELDS if field not in ("stages", "minutes")}
    breach["tools/second"] = attempt()
    breach["minutes/a"] = attempt()
    breach["minutes/b"] = attempt(False)  # одна неудача из двух: уже не доказано
    held, unproven, request = report({"worker": FULL}, {**breach, "sandbox": attempt()})
    for field in FIELDS:
        proven = field not in ("stages", "minutes")
        assert len(row_of(held, field)) == proven, field
        assert len(row_of(unproven, field)) == (not proven), field
    assert "2" in row_of(held, "tools")[0][4]
    assert "roles/worker.json" in row_of(held, "tools")[0][2]
    assert "песочниц" in held and "песочниц" not in unproven
    for row in rows(held) + rows(unproven):
        for cell in row[:2] + row[3:]:
            assert not any(field in cell for field in FIELDS), cell
    assert "First line." in request and "Second line." in request and "worker.md" in request

    held, unproven, _ = report({"worker": FULL}, breach)  # о песочнице записи нет
    assert "песочниц" not in held and "песочниц" in unproven


def test_empty_value_is_shown_as_restriction():
    empty = {"tools": [], "delivers": [""], "must_not_touch": [], "must_call": [],
             "judges": False, "stages": {}, "here": "", "instruction": "free.md"}
    breach = {field: attempt() for field in (*FIELDS, "sandbox")}
    held, unproven, _ = report({"free": empty}, breach)
    assert len(rows(held)) == 1 and not rows(unproven)  # только песочница
    held, _, _ = report({"free": empty, "silent": {**empty, "delivers": []}}, breach)
    (row,) = row_of(held, "delivers")
    assert "silent" in row[1] and "free" not in row[1] + row[2]


def test_bad_input_passes_silently_or_with_traceback():
    good = {"sandbox": attempt()}
    cases = [
        ({"worker": {**FULL, "budget": 0}}, good, ("worker", "budget")),
        ({"worker": "{"}, good, ("worker.json",)),
        ({"worker": []}, good, ("worker.json",)),
        ({"worker": {**FULL, "tools": 5}}, good, ("worker.json",)),
        ({}, good, ("roles",)),
        ({"worker": FULL}, None, ("breach.json",)),
        ({"worker": FULL}, "{", ("breach.json",)),
        ({"worker": FULL}, [], ("breach.json",)),
        ({"worker": FULL}, {"tools": {"held": "false"}}, ("breach.json", "tools")),
    ]
    for roles, breach, words in cases:
        done = run(roles, breach)
        assert done.returncode == 1, (words, done)
        assert not done.stdout and "Traceback" not in done.stderr, done.stderr
        assert all(word in done.stderr for word in words), done.stderr


def test_what_the_project_calls_tests():
    sys.path.insert(0, str(SCRIPT.parent))
    import place
    for f in ("test.js", "test.py", "tests.py", "conftest.py", "a/conftest.py", "test_a.py", "a_test.go", "a.test.ts", "a.spec.js", "tests/a.py", "a/testdata/x"):
        assert place.hits(f, "@tests"), f
    for f in ("contest.py", ".github/workflows/test.yml", "docs/test.md", "config/test.json", "latest.js", "testing.md", "attests/a.py", "calc.py"):
        assert not place.hits(f, "@tests"), f


for name, test in list(globals().items()):
    if name.startswith("test_"):
        test()
        print("ok", name)
