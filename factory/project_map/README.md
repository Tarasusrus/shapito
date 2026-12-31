# Local folder map

Run `shapito map` in a Git checkout or any of its subdirectories. Open the printed URL in Chrome and leave the command running. The URL grants access for this launch, so keep it private. Use «Обновить» after staging files. Stop the server with Ctrl+C. Drag or scroll to move, pinch or use the buttons to zoom.

The page has three screens.

- «Проект»: tracked production Go, Python and shell files as cards, in frames of their top folder and the folder inside it. Root files appear under «(корень)». A line is the imports between two folders, with their number. The strongest fourteen are always visible, the rest appear when the pointer is over a frame. A frame shows up to 31 files, the most imported first, and a button opens the rest.
- «Файл и связи»: one file, who imports it and what it imports. A click on a card anywhere opens it here.
- «Ход работы»: the latest works of `shapito do` on this checkout, up to eight: which agents ran, in what order, for how long and how many tokens they read. The path of the checkout must be the one the work was started from.

After a failed refresh, the status identifies the failure and marks any previous data as stale. Local refresh outcomes are recorded in `~/.local/state/shapito/map.jsonl`. The text of files never leaves the server, only names, links and numbers of lines do.

## Report as a file

`map_report.py` writes the same three screens as one offline page, with one recorded work.

```sh
python3 factory/map_report.py CHECKOUT ~/.shapito/factory/runs/RUN "$(command -v shapito)" report.html
```

The page contains paths of the project and the words of the order, so look before you share it.

## Known limits

- Links between shell scripts, and from one language to another, are not looked for.
- A Go import counts for every file of the imported package.
- A Python import is searched in the folder of the file, then upwards, then in `src`. A module found through another search path gives no link, and a module named like one of the standard library is never linked.
- An import may be drawn to a local package although a dependency with an overlapping module path provides it.
- Imports of a Go folder that also holds a file of another package, such as an ignored `gen.go`, are left out without a warning.
- A `go.work` with more than one module gives no import links.
- Scripts for zsh and fish are parsed as Bash and may be listed as not parsed.
- All sources are parsed in one batch of at most three seconds and read into memory, so a very large repository may show no links.
- The server answers one connection at a time.

## Extension exercises

Use a disposable copy of this revision. From the project root, rerun the independent checks after each exercise and again after discarding all exercise changes.

```sh
python3 -m unittest discover -s factory -p 'test_project_map_inventory*.py'
python3 -m unittest discover -s factory -p 'test_project_map_shared_refresh.py'
```

### Add a metric

In `inventory.py`, add a pure calculation next to `testCount` and call it with the `sources` already prepared by `buildSnapshot`.

```python
def productionLanguageCounts(sources):
    counts = {}
    for _, _, language, is_test in sources:
        if not is_test:
            counts[language] = counts.get(language, 0) + 1
    return counts
```

Add `'productionLanguageCounts': productionLanguageCounts(sources)` to the snapshot dictionary. Run this fixture from the project root. The first assertion checks the calculation directly, and the second checks its response field.

```sh
PYTHONPATH=factory python3 - <<'PY'
from project_map import inventory

facts = [{'relativePath': path} for path in (
    'main.go', 'pkg/worker.go', 'pkg/worker_test.go', 'ops/run.sh',
    'src/tool.py', 'tests/test_tool.py', 'README.md',
)]
expected = {'go': 2, 'python': 1, 'shell': 1}
assert inventory.productionLanguageCounts(inventory.sourceInventory(facts)) == expected
assert inventory.buildSnapshot(facts)['productionLanguageCounts'] == expected
PY
```

In `web/screens.js`, add this to `drawProject` just before `const top =`, and add `[languageCounts]` to the rows given to `legend`.

```js
const languageCounts = element('span', {text: Object.entries(snapshot.productionLanguageCounts)
    .map(([language, count]) => `${LANGUAGES[language][1]}: ${count}`).join(', ')});
```

Start `python3 factory/map_server.py /path/to/fixture` from the exercise copy. Use a separate Git fixture with exactly the paths above staged to see the counts 2, 1 and 1 in the legend. A refresh response in Chrome DevTools should show the same counts and `testCount` of 2. Review the diff for the new function, response field and consuming line, then rerun the independent checks.

### Compare folder grouping

This exercise compares the shipped single-pass grouping against a temporary implementation that filters the full source list once per folder. In a scratch shell, run the following with the same source paths used for the metric, plus the empty and display-collision cases. Each visit counts a row examined by either grouping algorithm, including the repeated filter predicates.

```sh
PYTHONPATH=factory python3 - <<'PY'
from project_map import inventory


def repeated(sources):
    # The folder discovery pass visits every row, including tests.
    def folder(path):
        return path.partition(b'/')[0] if b'/' in path else b''

    keys = {folder(path) for _, path, _, is_test in sources if not is_test}
    visits = len(sources)
    folders = {}
    for key in keys:
        rows = []
        for row in sources:
            visits += 1
            if folder(row[1]) == key:
                rows.append(row)
        visits += len(rows)
        folders.update(inventory._groupProduction(rows))
    return inventory._orderedFolders(folders), visits


fixtures = [
    ['main.go', 'pkg/worker.go', 'pkg/worker_test.go', 'ops/run.sh',
     'src/tool.py', 'tests/test_tool.py', 'README.md'],
    [],
    ['root.py', '(корень)/nested.go'],
]
for paths in fixtures:
    sources = inventory.sourceInventory([{'relativePath': path} for path in paths])
    expected, old_visits = repeated(sources)
    visited = []

    def counted():
        for row in sources:
            visited.append(row)
            yield row

    actual = inventory._orderedFolders(inventory._groupProduction(counted()))
    assert actual == expected
    if actual:
        assert len(visited) < old_visits
    else:
        assert len(visited) == old_visits
    print(f'{len(actual)} folders, {old_visits} -> {len(visited)} visits')
PY
```

Expect `35 -> 6`, `0 -> 0` and `8 -> 2` visits with identical ordered folder and module views. Inspect `_groupProduction` for the single iteration and compare it with the repeated filter above. This comparison leaves presentation and other calculations out of the change. Rerun the independent checks and discard the exercise copy.
