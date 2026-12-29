"""Load registered prompt text and the static configuration it authorizes."""

import hashlib
import json
import os
import subprocess

import place


class BadPrompt(Exception):
    pass


class Sources:
    def __init__(self):
        self.root = place.F.parent
        packaged = self.root / 'bin/shapito'
        self.binary = packaged if packaged.is_file() else place.H / 'bin/shapito'
        self.refs = {}
        self._bound = None

    def read(self, path):
        try:
            path = path.relative_to(self.root).as_posix()
            result = subprocess.run([self.binary, 'prompt-read', '-path', path],
                                    cwd=self.root, capture_output=True, text=True, timeout=10)
            if result.returncode:
                raise BadPrompt(result.stderr.strip() or f'{path}: passport check failed')
            prompt = json.loads(result.stdout)
            self.refs[path] = f"{prompt['id']}@{prompt['revision']}"
            return prompt['body']
        except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
            raise BadPrompt(f'{path}: cannot verify prompt passport: {exc}') from exc

    def bound(self, path):
        if self._bound is None:
            try:
                self._bound = json.loads(self.read(place.F / 'prompt-sources.md'))
            except ValueError as exc:
                raise BadPrompt('prompt-sources.md: invalid manifest') from exc
            if not isinstance(self._bound, dict):
                raise BadPrompt('prompt-sources.md: expected an object of source paths')
        name = path.relative_to(self.root).as_posix()
        try:
            raw = path.read_bytes()
        except OSError as exc:
            raise BadPrompt(f'{name}: {exc}') from exc
        if hashlib.sha256(raw).hexdigest() != self._bound.get(name):
            raise BadPrompt(f'{name}: static prompt source is missing from its passport or has unrecorded edits')
        return raw
