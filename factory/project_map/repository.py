"""Collect tracked-file facts from a pinned working tree."""

from contextlib import ExitStack, contextmanager
import os
from pathlib import Path
import re
import stat
import subprocess

from .inventory import isNamedInput


_DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
_FIRST_LINE_LIMIT = 4096
_INDEX_HEADER = re.compile(rb'(100644|100755|120000|160000) (?:[0-9a-f]{40}|[0-9a-f]{64}) [0-3]')
_GIT_OPERATIONS = {
    'discovery': ('rev-parse', '--show-toplevel'),
    'index': ('ls-files', '--stage', '-z'),
}


class RepositoryError(Exception):
    def __init__(self, stage):
        self.stage = stage
        super().__init__(f'Repository operation failed ({stage})')


def _git(root, stage):
    env = {name: os.environ[name] for name in ('PATH', 'SYSTEMROOT') if name in os.environ}
    env.update(LC_ALL='C', GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
               GIT_OPTIONAL_LOCKS='0')
    try:
        return subprocess.run(
            ['git', '-C', root, '-c', 'core.fsmonitor=false',
             '-c', f'core.hooksPath={os.devnull}', *_GIT_OPERATIONS[stage]],
            env=env, stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=10,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        raise RepositoryError(stage) from None


def _selected_root(path):
    selected = Path(path).resolve(strict=True)
    for candidate in (selected, *selected.parents):
        try:
            mode = (candidate / '.git').lstat().st_mode
        except FileNotFoundError:
            continue
        if stat.S_ISDIR(mode) or stat.S_ISREG(mode):
            return candidate
        break
    raise RepositoryError('discovery')


def _index_entries(output):
    if not output:
        return []
    records = output.split(b'\0')
    if records.pop() != b'':
        raise RepositoryError('index')
    entries = []
    for record in records:
        header, separator, path = record.partition(b'\t')
        match = _INDEX_HEADER.fullmatch(header)
        if not separator or match is None:
            raise RepositoryError('index')
        entries.append((path, match[1]))
    return entries


def _read_file(root_fd, parts):
    with ExitStack() as handles:
        parent_fd = root_fd
        for part in parts[:-1]:
            parent_fd = os.open(part, _DIRECTORY_FLAGS, dir_fd=parent_fd)
            handles.callback(os.close, parent_fd)
        leaf_fd = os.open(parts[-1], _FILE_FLAGS, dir_fd=parent_fd)
        handles.callback(os.close, leaf_fd)
        if not stat.S_ISREG(os.fstat(leaf_fd).st_mode):
            return None
        content = bytearray()
        while chunk := os.read(leaf_fd, 65536):
            content.extend(chunk)
        return bytes(content)


class _PinnedCheckout:
    def __init__(self, root, descriptor):
        self.root = root
        self._descriptor = descriptor

    def _check_root(self):
        try:
            if self._descriptor is not None and os.path.samestat(
                self.root.stat(), os.fstat(self._descriptor)
            ):
                return
        except OSError:
            pass
        raise RepositoryError('index')

    def collect(self):
        self._check_root()
        entries = _index_entries(_git(self.root, 'index'))
        self._check_root()
        facts = []
        issues = []
        seen = set()
        for path, mode in entries:
            if path in seen:
                continue
            seen.add(path)
            parts = path.split(b'/')
            if any(part in (b'', b'.', b'..') for part in parts):
                continue
            relative_path = path.decode('utf-8', errors='replace')
            named_input = isNamedInput(relative_path)
            if mode == b'160000':
                continue
            content = None
            if mode != b'120000':
                try:
                    content = _read_file(self._descriptor, parts)
                except OSError:
                    pass
            if content is None:
                if named_input:
                    issues.append(dict(rawRelativePath=path, path=relative_path,
                                       stage='read', reason='source-unavailable'))
                continue
            facts.append({
                'rawRelativePath': path,
                'relativePath': relative_path,
                'executable': mode == b'100755',
                'content': content,
                'firstLine': content[:_FIRST_LINE_LIMIT].partition(b'\n')[0].decode(
                    'utf-8', errors='replace'),
            })
        return facts, issues


@contextmanager
def pin_checkout(path):
    """Open a checkout selected by a directory within its working tree."""
    with ExitStack() as handles:
        try:
            root = _selected_root(path)
            descriptor = os.open(root, _DIRECTORY_FLAGS)
            handles.callback(os.close, descriptor)
            if _git(root, 'discovery') != os.fsencode(root) + b'\n':
                raise RepositoryError('discovery')
            if not os.path.samestat(root.stat(), os.fstat(descriptor)):
                raise RepositoryError('discovery')
        except (OSError, ValueError, RuntimeError):
            raise RepositoryError('discovery') from None

        checkout = _PinnedCheckout(root, descriptor)
        try:
            yield checkout
        finally:
            checkout._descriptor = None
