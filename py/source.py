"""Read Lean compiler source ranges and cache batched external signatures."""
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile

from rebuild import BASE
from lean_syntax import body_start

import target
PROJECT = target.PROJECT
CACHE = target.MAP / 'checks.sqlite'


@lru_cache(maxsize=4)
def lean_metadata(file):
    return json.loads((PROJECT / '.lake/build/lib/lean' / file).with_suffix('.ilean').read_bytes())


@lru_cache(maxsize=4)
def source_lines(file):
    return (PROJECT / 'src' / file).read_bytes().decode().split('\n')


def column(line, utf16):
    return len(line.encode('utf-16-le')[:utf16 * 2].decode('utf-16-le'))


class Source:
    def __init__(self, name, file, line):
        path = Path(file)
        if path.is_absolute() or '..' in path.parts or path.suffix != '.lean':
            raise ValueError(f'Invalid source file: {file}')
        try:
            self.metadata = lean_metadata(file)
            lines = source_lines(file)
        except FileNotFoundError as error:
            raise ValueError(f'No compiled project source for {name}') from error
        decls = self.metadata['decls']
        spelling = name.split('@', 1)[0]
        span = decls.get(spelling)
        if span is None:
            short = spelling.rsplit('.', 1)[-1]
            matches = [loc for raw, loc in decls.items()
                       if loc[4] == (line or 0) - 1 and raw.rsplit('.', 1)[-1] == short]
            if matches:
                span = matches[0]  # several same-line candidates: take the first
            elif line:
                text = lines[line - 1] if 0 < line <= len(lines) else ''
                span = (line - 1, 0, line - 1, len(text.encode('utf-16-le')) // 2)  # fall back to the indexed line
            else:
                raise ValueError(f'No unique source declaration for {name}')
            self.approximate = True
        start, col, end, last = span[:4]
        self.span = span[:4]
        self.file = file
        first_char = column(lines[start], col)
        last_char = column(lines[end], last)
        self.text = (lines[start][first_char:last_char] if start == end else
                     '\n'.join([lines[start][first_char:], *lines[start + 1:end], lines[end][:last_char]]))
        self.separator = body_start(self.text)

    @property
    def signature(self):
        return self.text[:self.separator.end()] if self.separator and self.separator[0] == ':=' else (
            self.text[:self.separator.start()] if self.separator else self.text)

    def signature_names(self):
        start, col = self.span[:2]
        prefix = self.signature.split('\n')
        last = prefix[-1].rstrip('\r')
        end = (start + len(prefix) - 1, (col if len(prefix) == 1 else 0)
               + len(last.encode('utf-16-le')) // 2)
        for key, value in self.metadata.get('references', {}).items():
            constant = json.loads(key).get('c')
            if constant and any((start, col) <= tuple(use[:2]) < end
                                for use in value.get('usages', ())):
                yield constant['n']


def lean_name(name):
    parts = re.findall(r'«[^»\r\n]*»|[^.«»\r\n]+', name)
    if '.'.join(parts) != name or not parts:
        raise ValueError(f'Invalid Lean name: {name}')
    return '_root_.' + '.'.join(part if part.startswith('«') else f'«{part}»' for part in parts)


def mathlib_check(names, *, cache=None, allow_missing=False):
    if not names:
        return {}
    cache = CACHE if cache is None else cache
    names = list(dict.fromkeys(names))
    with sqlite3.connect(cache, timeout=60) as db:
        db.execute('CREATE TABLE IF NOT EXISTS checks(name TEXT PRIMARY KEY, statement TEXT NOT NULL)')
        found = {}
        for name in names:
            row = db.execute('SELECT statement FROM checks WHERE name=?', (name,)).fetchone()
            if row:
                found[name] = row[0]
        missing = [name for name in names if name not in found]
        if not missing:
            return found
        with tempfile.TemporaryDirectory(dir=cache.parent) as temp:
            path = Path(temp) / 'Checks.lean'
            path.write_text('import Mathlib\n' + ''.join(f'#check {lean_name(name)}\n' for name in missing))
            result = subprocess.run(['lake', 'env', 'lean', '--json', str(path)],
                                    cwd=PROJECT, env={**os.environ, 'TMPDIR': temp},
                                    capture_output=True, text=True, timeout=180)
        errors = []
        unknown = set()
        for line in result.stdout.splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            index = (event.get('pos') or {}).get('line', 0) - 2
            if event.get('severity') == 'information' and 0 <= index < len(missing):
                found[missing[index]] = event['data'].rstrip('\n')
            elif event.get('severity') == 'error':
                errors.append(event['data'])
                if (0 <= index < len(missing)
                        and event.get('kind', '').startswith('lean.unknownIdentifier')):
                    unknown.add(missing[index])
        if allow_missing and result.returncode:
            if not errors or len(errors) != len(unknown) or set(missing) - found.keys() != unknown:
                raise RuntimeError((result.stderr or result.stdout).strip() or 'Lean #check failed')
        elif not found and result.returncode:
            raise ValueError((result.stderr or result.stdout).strip() or 'Lean #check failed')
        db.executemany('INSERT OR IGNORE INTO checks VALUES (?,?)', (
            (name, found[name]) for name in missing if name in found))
        return found
