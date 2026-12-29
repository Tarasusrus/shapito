"""Calculate inventory views from tracked-file facts."""

import os
from pathlib import PurePosixPath
import shlex


_LANGUAGES = {'.go': 'go', '.py': 'python', '.sh': 'shell'}
_SHELLS = {'sh', 'bash', 'dash', 'ash', 'ksh', 'zsh', 'fish'}
_ROOT_KEY = 'root'


def isNamedInput(path):
    name = PurePosixPath(path)
    return (name.suffix in _LANGUAGES or name.name in {'go.mod', 'go.work'}
            or (name.name == 'modules.txt' and name.parent.name == 'vendor'))


def classifySource(fact):
    suffix = PurePosixPath(fact['relativePath']).suffix
    if suffix:
        return _LANGUAGES.get(suffix)
    line = fact.get('firstLine') or ''
    if not line.startswith('#!'):
        return None
    try:
        words = shlex.split(line[2:])
    except ValueError:
        return None
    if not words:
        return None
    interpreter = PurePosixPath(words[0]).name
    if interpreter == 'env':
        args = words[1:]
        if args[:1] == ['-S']:
            args = args[1:]
        interpreter = args[0] if args else ''
    return 'shell' if interpreter in _SHELLS else None


def isTestSource(relativePath, language):
    basename = PurePosixPath(relativePath).name
    in_tests = relativePath.startswith('tests/')
    if language == 'go':
        return basename.endswith('_test.go')
    if language == 'python':
        return in_tests or basename.startswith(('test_', 'conftest'))
    return language == 'shell' and (in_tests or basename.startswith('test_'))


def sourceInventory(facts):
    sources = []
    for fact in facts:
        language = classifySource(fact)
        if language is None:
            continue
        path = fact['relativePath']
        raw_path = fact.get('rawRelativePath')
        if raw_path is None:
            raw_path = os.fsencode(path)
        sources.append((path, raw_path, language, isTestSource(path, language)))
    return sorted(sources)


def _groupProduction(sources):
    folders = {}
    for path, raw_path, language, is_test in sources:
        if is_test:
            continue
        raw_folder, separator, _ = raw_path.partition(b'/')
        key = 'folder-' + raw_folder.hex() if separator else _ROOT_KEY
        label = path.split('/', 1)[0] if separator else '(корень)'
        if key not in folders:
            folders[key] = {'folderKey': key, 'label': label, 'modules': []}
        folders[key]['modules'].append({'relativePath': path, 'language': language})
    return folders


def folderMap(facts):
    return _orderedFolders(_groupProduction(sourceInventory(facts)))


def folderModules(facts, folderKey):
    folder = _groupProduction(sourceInventory(facts)).get(folderKey)
    return folder['modules'] if folder else []


def _orderedFolders(folders):
    return sorted(folders.values(), key=lambda folder: (folder['label'], folder['folderKey']))


def testCount(sources):
    return sum(is_test for _, _, _, is_test in sources)


def buildSnapshot(facts, *, sources=None):
    if sources is None:
        sources = sourceInventory(facts)
    return {'folders': _orderedFolders(_groupProduction(sources)),
            'testCount': testCount(sources), 'stale': False}
