"""Write typed map outcomes to a private local log."""

from contextlib import contextmanager
import json
import os
import secrets
import stat


_GIT_STAGES = {'discovery', 'index'}


class Diagnostics:
    def __init__(self, stream):
        self._stream = stream
        self._project_id = secrets.token_hex(16)

    def refresh(self, *, issue=None):
        if issue is None:
            self._write('refresh', 'success')
        else:
            self._write('refresh', 'partial', stageOrMetric=issue['stage'],
                        reasonCode=issue['reason'].replace('-', '_'))

    def git_failure(self, stage):
        if stage not in _GIT_STAGES:
            raise ValueError('Unknown Git stage')
        operation = 'startup' if stage == 'discovery' else 'refresh'
        self._write(operation, 'failure', stageOrMetric=stage, reasonCode='git_unavailable')

    def _write(self, operation, outcome, **details):
        record = dict(operation=operation, projectOrRunId=self._project_id, outcome=outcome,
                      **details)
        self._stream.write(json.dumps(record) + '\n')
        self._stream.flush()


@contextmanager
def open_diagnostics(path):
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK
    descriptor = os.open(path, flags, 0o600)
    try:
        info = os.fstat(descriptor)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077):
            raise OSError('Diagnostics must be a private regular file')
        with os.fdopen(descriptor, 'a', encoding='utf-8', closefd=False) as stream:
            yield Diagnostics(stream)
    finally:
        os.close(descriptor)
