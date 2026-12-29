"""Send confined Go source bytes to the installed parser and validate its reply."""

from base64 import b64encode
import json
import os
import subprocess


class WorkerFailure(Exception):
    pass


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('Duplicate JSON key')
    return result


def _valid_result(row, line_limit):
    if set(row) != {'ID', 'Status', 'Package', 'Imports', 'Launches', 'CodeLines'}:
        return False
    imports, launches, lines = row['Imports'], row['Launches'], row['CodeLines']
    if not all(isinstance(value, list) for value in (imports, launches, lines)):
        return False
    if row['Status'] == 'invalid':
        return row['Package'] == '' and not (imports or launches or lines)
    if (row['Status'] != 'ok' or not isinstance(row['Package'], str)
            or not row['Package'] or not lines):
        return False

    def valid_line(line):
        return type(line) is int and 1 <= line <= line_limit

    return (all(valid_line(line) for line in lines)
            and lines == sorted(set(lines))
            and all(isinstance(item, dict) and set(item) == {'Path', 'Line'}
                    and isinstance(item['Path'], str) and valid_line(item['Line'])
                    for item in (*imports, *launches)))


def _valid_auxiliary(row, kind):
    if set(row) != {'ID', 'Status', 'Module', 'Requirements', 'Replacements', 'Uses'}:
        return False
    module, requirements, replacements, uses = (
        row['Module'], row['Requirements'], row['Replacements'], row['Uses'])
    if not isinstance(module, str) or not all(isinstance(value, list)
                                              for value in (requirements, replacements, uses)):
        return False
    if row['Status'] == 'invalid':
        return not (module or requirements or replacements or uses)
    if row['Status'] != 'ok':
        return False
    if kind == 'shell':
        return not (module or requirements or replacements or uses)
    if kind == 'module' and (not module or uses):
        return False
    if kind == 'workspace' and (module or requirements):
        return False
    return (all(isinstance(path, str) for path in uses)
            and all(_valid_fields(item, {'Path': str, 'Version': str}) for item in requirements)
            and all(_valid_fields(item, {'Path': str, 'Version': str, 'Destination': str,
                                         'Local': bool}) for item in replacements))


def _valid_fields(item, fields):
    return (isinstance(item, dict) and item.keys() == fields.keys()
            and all(type(item[key]) is field_type for key, field_type in fields.items()))


def parse_sources(worker, sources, auxiliary=()):
    if not sources and not auxiliary:
        return {}
    if worker is None or not os.path.isabs(worker):
        raise WorkerFailure('worker-unavailable')
    files = {}

    def entry(fact, kind=None):
        key = str(len(files))
        files[key] = fact, kind
        row = {'ID': key, 'Source': b64encode(fact['content']).decode('ascii')}
        if kind is not None:
            row['Kind'] = kind
        return row

    batch = {'Version': 1, 'Files': [entry(fact) for fact in sources]}
    if auxiliary:
        batch['Auxiliary'] = [entry(fact, kind) for fact, kind in auxiliary]
    try:
        reply = subprocess.run([worker, '_go-worker'], input=json.dumps(batch).encode('ascii'),
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={},
                               check=True, timeout=3).stdout
    except subprocess.TimeoutExpired:
        raise WorkerFailure('worker-timeout') from None
    except (OSError, subprocess.CalledProcessError):
        raise WorkerFailure('worker-unavailable') from None
    try:
        rows = json.loads(reply, object_pairs_hook=_unique_object)
        if not isinstance(rows, list) or len(rows) != len(files):
            raise ValueError
        # Reject escaped lone surrogates before any returned path is encoded.
        json.dumps(rows, ensure_ascii=False).encode('utf-8')
        results = {}
        for row in rows:
            key = row.get('ID') if isinstance(row, dict) else None
            if not isinstance(key, str) or key not in files:
                raise ValueError
            fact, kind = files.pop(key)
            valid = (_valid_auxiliary(row, kind) if kind else
                     _valid_result(row, fact['content'].count(b'\n') + 1))
            if not valid:
                raise ValueError
            results[fact['rawRelativePath']] = row
        return results
    except (ValueError, RecursionError):
        raise WorkerFailure('worker-invalid-reply') from None
