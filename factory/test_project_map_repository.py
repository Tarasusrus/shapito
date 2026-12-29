"""Repository adapter contract checks against disposable Git checkouts."""

import builtins
from collections import Counter
import errno
from contextlib import contextmanager
import importlib
import io
import os
from pathlib import Path
import shlex
import shutil
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from test_project_map_trials import git


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def adapter(self):
        try:
            return importlib.import_module('project_map.repository')
        except ModuleNotFoundError as error:
            if error.name not in ('project_map', 'project_map.repository'):
                raise
            self.fail('The project map repository adapter is missing')

    def checkout(self, name):
        root = self.root / name
        root.mkdir()
        git(root, 'init', '--quiet')
        return root

    def write(self, root, path, text):
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text + '\n', encoding='utf-8')
        return target

    def install_monitor(self, checkout):
        marker = self.root / 'monitor marker'
        monitor = self.root / 'monitor'
        monitor.write_text(
            f'#!/bin/sh\nprintf ran > {shlex.quote(str(marker))}\nexit 1\n',
            encoding='utf-8',
        )
        monitor.chmod(0o700)
        git(checkout, 'config', 'core.fsmonitor', str(monitor))
        git(checkout, 'ls-files', '--stage', '-z')
        self.assertEqual(marker.read_bytes(), b'ran')
        marker.unlink()
        return marker

    @contextmanager
    def trace_sources(self, bytes_read=None):
        """Record successful opens and descriptor reads by file identity."""
        opened = []
        reads = []
        real_open = os.open
        real_read = os.read
        real_pipe = os.pipe
        real_stat = os.stat
        real_fstat = os.fstat

        anonymous_pipes = set()

        def identity(info):
            return info.st_dev, info.st_ino

        def pipe():
            descriptors = real_pipe()
            anonymous_pipes.update(identity(real_fstat(fd)) for fd in descriptors)
            return descriptors

        def record(descriptor, events, fifo_error=None):
            info = real_fstat(descriptor)
            file_identity = identity(info)
            if stat.S_ISFIFO(info.st_mode):
                if file_identity in anonymous_pipes:
                    return
                if fifo_error:
                    self.fail(fifo_error)
            events.append(file_identity)

        def refuse_blocking_fifo(path, nonblocking, dir_fd=None):
            if nonblocking or isinstance(path, int):
                return
            try:
                info = real_stat(path, dir_fd=dir_fd)
            except OSError:
                return
            self.assertFalse(stat.S_ISFIFO(info.st_mode), 'Potentially blocking FIFO open')

        def descriptor_open(path, flags, mode=0o777, *, dir_fd=None):
            refuse_blocking_fifo(path, flags & os.O_NONBLOCK, dir_fd)
            descriptor = real_open(path, flags, mode, dir_fd=dir_fd)
            record(descriptor, opened)
            return descriptor

        def stream_open(original):
            def observed(path, *args, **kwargs):
                refuse_blocking_fifo(path, False)
                stream = original(path, *args, **kwargs)
                record(stream.fileno(), opened, 'FIFO opened as stream')
                return stream
            return observed

        def descriptor_read(descriptor, size):
            record(descriptor, reads, 'FIFO read')
            data = real_read(descriptor, size)
            if bytes_read is not None:
                bytes_read[identity(real_fstat(descriptor))] += len(data)
            return data

        with patch('os.open', descriptor_open), patch('os.read', descriptor_read), \
                patch('os.pipe', pipe), \
                patch('builtins.open', stream_open(builtins.open)), \
                patch('io.open', stream_open(io.open)):
            yield opened, reads

    def assert_no_access(self, events, *paths):
        for path in paths:
            info = path.stat()
            for event in events:
                self.assertNotIn((info.st_dev, info.st_ino), event, str(path))

    def assert_git(self, trace, operations):
        self.assertEqual(len(trace.call_args_list), len(operations))
        allowed = {
            'PATH', 'SYSTEMROOT', 'LANG', 'LANGUAGE', 'LC_ALL', 'LC_CTYPE',
            'GIT_CONFIG_NOSYSTEM', 'GIT_CONFIG_GLOBAL', 'GIT_CONFIG_SYSTEM',
            'GIT_OPTIONAL_LOCKS',
        }
        for call, (checkouts, operation) in zip(trace.call_args_list, operations):
            args = [os.fsdecode(arg) for arg in (call.args[0] if call.args else call.kwargs['args'])]
            self.assertEqual(Path(args[0]).name, 'git')
            self.assertFalse(call.kwargs.get('shell', False))
            self.assertEqual(tuple(args[-len(operation):]), operation)
            options = args[1:-len(operation)]
            self.assertEqual(len(options), 6)
            pairs = dict(zip(options[1::2], options[::2]))
            self.assertEqual(pairs.get('core.fsmonitor=false'), '-c')
            self.assertEqual(pairs.get('core.hooksPath=/dev/null'), '-c')
            checkout_arg = options[options.index('-C') + 1]
            self.assertIn(Path(checkout_arg), checkouts)
            env = {os.fsdecode(key): os.fsdecode(value) for key, value in call.kwargs['env'].items()}
            self.assertLessEqual(set(env), allowed)
            self.assertEqual(env.get('GIT_OPTIONAL_LOCKS'), '0')
            self.assertEqual(env.get('GIT_CONFIG_GLOBAL'), os.devnull)
            self.assertTrue(env.get('GIT_CONFIG_NOSYSTEM') == '1' or
                            env.get('GIT_CONFIG_SYSTEM') == os.devnull)

    def test_startup_and_refresh_keep_selected_checkout_boundary(self):
        selected = self.checkout('selected checkout')
        sibling = self.checkout('sibling checkout')
        nested = selected / 'src' / 'nested'
        nested.mkdir(parents=True)
        local = self.write(selected, 'src/shared.py', 'SELECTED_SOURCE')
        foreign = self.write(sibling, 'src/shared.py', 'SIBLING_SOURCE')
        git(selected, 'add', 'src/shared.py')
        git(sibling, 'add', 'src/shared.py')
        marker = self.install_monitor(selected)
        adapter = self.adapter()
        discovery = ({selected, nested}, ('rev-parse', '--show-toplevel'))
        listing = ({selected}, ('ls-files', '--stage', '-z'))
        poison = {
            'GIT_DIR': str(sibling / '.git'), 'GIT_WORK_TREE': str(sibling),
            'GIT_INDEX_FILE': str(sibling / '.git' / 'index'),
            'GIT_CONFIG_COUNT': '1', 'GIT_CONFIG_KEY_0': 'core.worktree',
            'GIT_CONFIG_VALUE_0': str(sibling), 'GIT_CONFIG_PARAMETERS': "'core.bare=true'",
            'GIT_CONFIG_GLOBAL': str(sibling / '.git' / 'config'),
            'GIT_CONFIG_SYSTEM': str(sibling / '.git' / 'config'), 'GIT_CONFIG_NOSYSTEM': '0',
            'MAP_FIXTURE_UNRELATED_ENV': 'do not pass',
        }
        with patch.dict(os.environ, poison):
            with self.trace_sources() as initial, patch('subprocess.Popen', wraps=subprocess.Popen) as trace:
                pinned = self.enterContext(adapter.pin_checkout(nested))
                facts, _ = pinned.collect()
            self.assert_git(trace, [discovery, listing])
            self.assert_selected(facts)
            self.assert_no_access(initial, foreign)

        git(selected, 'config', 'core.worktree', str(sibling))
        self.assertEqual(git(nested, 'rev-parse', '--show-toplevel', guarded=True),
                         os.fsencode(sibling) + b'\n')
        with patch.dict(os.environ, poison):
            with self.trace_sources() as startup, patch('subprocess.Popen', wraps=subprocess.Popen) as trace:
                with self.assertRaises(adapter.RepositoryError) as failure:
                    with adapter.pin_checkout(nested):
                        self.fail('Startup accepted a Git root outside the selected checkout')
            self.assertEqual(failure.exception.stage, 'discovery')
            self.assert_git(trace, [discovery])
            self.assert_no_access(startup, local, foreign)

            with self.trace_sources() as refresh, patch('subprocess.Popen', wraps=subprocess.Popen) as trace:
                facts, _ = pinned.collect()
            self.assert_git(trace, [listing])
            self.assert_selected(facts)
            self.assert_no_access(refresh, foreign)
        self.assertFalse(marker.exists())

    def assert_selected(self, facts):
        self.assertEqual([fact['relativePath'] for fact in facts], ['src/shared.py'])
        self.assertIn('SELECTED_SOURCE', facts[0]['firstLine'])
        self.assertNotIn('SIBLING_SOURCE', repr(facts))

    def git_index_shim(self, output):
        """Inject index bytes for cases real Git refuses to store."""
        bindir = self.root / 'bin'
        bindir.mkdir()
        shim = bindir / 'git'
        status = self.root / 'status'
        real_git = shlex.quote(shutil.which('git'))
        shim.write_text(
            '#!/bin/sh\nfor arg do\n'
            '  if [ "$arg" = ls-files ]; then\n'
            f'    cat {shlex.quote(str(output))}\n'
            f'    exit "$(cat {shlex.quote(str(status))})"\n'
            '  fi\ndone\n'
            f'exec {real_git} "$@"\n', encoding='utf-8',
        )
        shim.chmod(0o700)
        self.enterContext(patch.dict(os.environ, PATH=str(bindir) + os.pathsep + os.environ['PATH']))
        return status

    def test_collection_skips_unsafe_index_and_working_tree_entries(self):
        selected = self.checkout('selected')
        outside = self.root / 'outside'
        outside.mkdir()
        foreign = self.write(outside, 'external.py', 'EXTERNAL_SENTINEL')
        directory_target = self.write(outside, 'linked_dir/source.py', 'DIRECTORY_SENTINEL')
        self.write(selected, 'safe.py', 'SAFE_SOURCE')
        leaf = self.write(selected, 'leaf.py', 'LOCAL_LEAF')
        intermediate = self.write(selected, 'nested/source.py', 'LOCAL_NESTED').parent
        pipe = self.write(selected, 'pipe.py', 'LOCAL_PIPE')
        (selected / 'tracked_link.py').symlink_to(foreign)
        self.write(selected, 'conflict.py', 'CONFLICT_SOURCE')
        for name, fallback, text in (
            (b'invalid-\xff.py', 'unicode-é.py', b'RAW_ONE'),
            (b'invalid-\xfe.py', 'unicode-ø.py', b'RAW_TWO'),
        ):
            try:
                stream = open(os.path.join(os.fsencode(selected), name), 'wb')
            except OSError as error:
                if error.errno != errno.EILSEQ:
                    raise
                # macOS volumes can reject byte names outside UTF-8.
                stream = (selected / fallback).open('wb')
            with stream:
                stream.write(text + b'\n')
        git(selected, 'add', '--all')
        index = git(selected, 'ls-files', '--stage', '-z')
        conflict = next(line for line in index.split(b'\0') if line.endswith(b'\tconflict.py'))
        oid = conflict.split()[1]
        for stage in (1, 2, 3):
            index += b'100644 ' + oid + f' {stage}\tconflict.py\0'.encode()
        index = index.replace(conflict + b'\0', b'')
        submodule = self.write(selected, 'submodule.py/source.py', 'GITLINK_SENTINEL').parent
        unsafe_local = self.write(selected, 'untracked.py', 'UNSAFE_PATH_SENTINEL')
        index += b'160000 ' + oid + b' 0\tsubmodule.py\0'
        for unsafe in (os.fsencode(foreign), b'../outside/external.py', b'./untracked.py',
                       b'nested/../untracked.py', b'nested//source.py'):
            index += b'100644 ' + oid + b' 0\t' + unsafe + b'\0'
        output = self.root / 'index bytes'
        output.write_bytes(index)
        status = self.git_index_shim(output)
        status.write_text('0\n', encoding='ascii')

        leaf.unlink()
        leaf.symlink_to(foreign)
        (intermediate / 'source.py').unlink()
        intermediate.rmdir()
        intermediate.symlink_to(directory_target.parent, target_is_directory=True)
        pipe.unlink()
        os.mkfifo(pipe)
        adapter = self.adapter()

        with self.trace_sources() as initial:
            pinned = self.enterContext(adapter.pin_checkout(selected))
            facts, skips = pinned.collect()
        self.assert_safe_facts(facts, skips)
        self.assert_no_access(initial, foreign, directory_target, submodule, unsafe_local)

        second_foreign = self.write(outside, 'refreshed.py', 'REFRESH_SENTINEL')
        leaf.unlink()
        leaf.symlink_to(second_foreign)
        self.write(selected, 'safe.py', 'SAFE_REFRESH')
        with self.trace_sources() as refresh:
            facts, skips = pinned.collect()
        self.assert_safe_facts(facts, skips, 'SAFE_REFRESH')
        self.assert_no_access(refresh, foreign, directory_target, second_foreign, submodule, unsafe_local)

    def assert_safe_facts(self, facts, skips, safe_line='SAFE_SOURCE'):
        self.assertCountEqual(
            [fact['firstLine'].rstrip('\r\n') for fact in facts],
            [safe_line, 'CONFLICT_SOURCE', 'RAW_ONE', 'RAW_TWO'],
        )
        self.assertEqual(len([fact for fact in facts if fact['relativePath'] == 'conflict.py']), 1)
        self.assertEqual(len([fact for fact in facts if fact['relativePath'] == 'safe.py']), 1)
        self.assertNotIn('SENTINEL', repr((facts, skips)))

    def test_collection_reads_full_inputs_once_for_inventory(self):
        from project_map.inventory import buildSnapshot

        selected = self.checkout('selected')
        sources = {
            'root.py': 'pass',
            '(корень)/actual.go': 'package actual',
            'tools/refresh': '#!/usr/bin/env bash\n# ' + 'x' * 9000,
            'qa/worker_test.go': 'package qa',
            'go.mod': '// ' + 'x' * 5000 + '\nmodule example.org/local\n\ngo 1.22',
            'links/leaf.py': 'pass',
            'ancestor/source.py': 'pass',
        }
        local = {name: self.write(selected, name, data) for name, data in sources.items()}
        git(selected, 'add', '--all')
        external_leaf = self.write(self.root, 'external.py', 'EXTERNAL_SENTINEL')
        external_ancestor = self.write(self.root, 'outside/source.py', 'ANCESTOR_SENTINEL')
        leaf = local.pop('links/leaf.py')
        leaf.unlink()
        leaf.symlink_to(external_leaf)
        ancestor = local.pop('ancestor/source.py')
        ancestor.unlink()
        ancestor.parent.rmdir()
        ancestor.parent.symlink_to(external_ancestor.parent, target_is_directory=True)
        untracked = self.write(selected, 'folder-719/added.sh', '#!/bin/sh')
        pinned = self.enterContext(self.adapter().pin_checkout(selected / 'tools'))

        for staged in (False, True):
            with self.subTest(staged=staged):
                if staged:
                    git(selected, 'add', '--', 'folder-719/added.sh')
                    local['folder-719/added.sh'] = untracked
                byte_counts = Counter()
                with self.trace_sources(byte_counts) as accesses:
                    facts, _ = pinned.collect()
                    snapshot = buildSnapshot(facts)
                self.assert_no_access(accesses, external_leaf, external_ancestor,
                                      external_ancestor.parent)
                if not staged:
                    self.assert_no_access(accesses, untracked)
                self.assertNotIn('SENTINEL', repr(facts))
                self.assertEqual(snapshot['testCount'], 1)
                folders = snapshot['folders']
                self.assertEqual(len({folder['folderKey'] for folder in folders}), len(folders))
                self.assertCountEqual(
                    [(folder['label'], module['relativePath'], module['language'])
                     for folder in folders for module in folder['modules']],
                    [('(корень)', 'root.py', 'python'), ('(корень)', '(корень)/actual.go', 'go'),
                     ('tools', 'tools/refresh', 'shell')]
                    + ([('folder-719', 'folder-719/added.sh', 'shell')] if staged else []),
                )
                self.assertEqual(len(folders), 4 if staged else 3)
                for path in local.values():
                    with self.subTest(path=path.name):
                        info = path.stat()
                        identity = (info.st_dev, info.st_ino)
                        self.assertEqual(accesses[0].count(identity), 1)
                        self.assertEqual(byte_counts[identity], info.st_size)

    def test_missing_sources_keep_distinct_raw_issue_identity(self):
        selected = self.checkout('selected')
        raw_names = (b'missing-\xff.py', b'missing-\xfe.py')
        self.write(selected, 'healthy.py', 'pass')
        git(selected, 'add', '--', 'healthy.py')
        blob = git(selected, 'rev-parse', ':healthy.py').strip()
        # Stage missing byte paths without creating them on the host volume.
        index_entries = b''.join(b'100644 ' + blob + b'\t' + name + b'\0' for name in raw_names)
        subprocess.run(
            ['git', '-C', str(selected), 'update-index', '-z', '--index-info'],
            input=index_entries,
            check=True,
        )
        pinned = self.enterContext(self.adapter().pin_checkout(selected))
        for _ in range(2):
            facts, issues = pinned.collect()
            self.assertIn('healthy.py', [fact['relativePath'] for fact in facts])
            self.assertEqual(len(issues), 2)
            self.assertTrue(all(isinstance(issue, dict) for issue in issues), issues)
            self.assertCountEqual([issue['rawRelativePath'] for issue in issues], raw_names)
            for issue in issues:
                self.assertEqual(issue['path'], 'missing-\ufffd.py')
                self.assertEqual(issue['stage'], 'read')
                self.assertEqual(issue['reason'], 'source-unavailable')
                self.assertNotIn(str(selected), repr(issue))

    def test_index_failure_or_malformed_output_has_safe_stage_and_no_fallback(self):
        selected = self.checkout('selected')
        source = self.write(selected, 'safe.py', 'SAFE_SOURCE')
        git(selected, 'add', 'safe.py')
        valid = git(selected, 'ls-files', '--stage', '-z')
        output = self.root / 'index bytes'
        status = self.git_index_shim(output)
        adapter = self.adapter()
        pinned = self.enterContext(adapter.pin_checkout(selected))
        for code, payload in ((17, valid), (0, valid + b'MALFORMED_SENTINEL\0')):
            with self.subTest(code=code):
                status.write_text(str(code) + '\n', encoding='ascii')
                output.write_bytes(payload)
                with self.trace_sources() as accesses, patch('subprocess.Popen', wraps=subprocess.Popen) as trace:
                    with self.assertRaises(adapter.RepositoryError) as failure:
                        pinned.collect()
                self.assertEqual(failure.exception.stage, 'index')
                self.assertNotIn('MALFORMED_SENTINEL', str(failure.exception))
                self.assertNotIn(str(selected), str(failure.exception))
                self.assert_no_access(accesses, source)
                self.assert_git(trace, [({selected}, ('ls-files', '--stage', '-z'))])
