"""Regenerate a clean index from the reproducible build's raw map and source rows."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile

from layout import layout, write_units

BASE = Path(__file__).resolve().parents[1]
import target
INDEX = target.MAP
INITIAL = target.INITIAL
STATIC = ('decl', 'sources', 'raw_unit', 'dom')
INDEXES = ('decl_name', 'decl_short', 'unit_parent', 'member_unit',
           'dom_parent', 'dom_raw', 'raw_parent')


def hashes(db):
    result = {}
    for key, tables in [('hierarchy', ('unit', 'membership')), ('sources', ('sources',))]:
        digest = hashlib.sha256()
        for table in tables:
            for row in db.execute(f'SELECT * FROM {table} ORDER BY id'):
                digest.update(json.dumps(row, separators=(',', ':')).encode() + b'\n')
        result[key] = digest.hexdigest()
    return result


def bucket_keys(rows):
    children = {}
    buckets = []
    for node, parent in rows:
        if node < 0:
            buckets.append(node)
        if parent is not None and parent < 0:
            children.setdefault(parent, []).append(node)
    # The original build allocated each bucket before its nested buckets.
    keys = {}
    for node in sorted(buckets):
        keys[node] = tuple(sorted((0, keys[child]) if child < 0 else (1, child)
                                  for child in children[node]))
    return keys


def rebuild():
    if (INDEX / 'index.sqlite').exists():
        raise SystemExit('Move the current index aside before rebuilding.')
    with tempfile.TemporaryDirectory(dir=INDEX) as temp:
        temp = Path(temp)
        with sqlite3.connect(temp / 'index.sqlite') as db:
            db.execute('ATTACH DATABASE ? AS initial', (INITIAL.as_uri() + '/index.sqlite?mode=ro',))
            db.executescript('PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;')
            for table in (*STATIC, 'unit', 'membership'):
                sql, = db.execute('SELECT sql FROM initial.sqlite_master WHERE name=?', (table,)).fetchone()
                db.execute(sql)
                if table in STATIC:
                    db.execute(f'INSERT INTO main.{table} SELECT * FROM initial.{table}')
            db.execute('CREATE TABLE forced_exit(id INTEGER PRIMARY KEY, caller TEXT, time TEXT)')
            db.execute('CREATE TABLE exit_override(id INTEGER PRIMARY KEY, flag INTEGER)')
            for index in INDEXES:
                sql, = db.execute('SELECT sql FROM initial.sqlite_master WHERE name=?', (index,)).fetchone()
                db.execute(sql)
            raw = {}
            for node, parent, lines, own, kind, exits in db.execute('SELECT * FROM main.raw_unit'):
                raw[node] = (tuple(json.loads(exits)), [], parent, lines, own, kind, False)
            for node, owner in db.execute('SELECT id,raw FROM main.dom ORDER BY id'):
                raw[owner][1].append(node)
            displayed = layout(raw, ())
            reference = {key: node for node, key in bucket_keys(db.execute(
                'SELECT id,parent FROM initial.unit')).items()}
            current = bucket_keys((node, row[2]) for node, row in displayed.items())
            redirects = {node: reference[key] for node, key in current.items()}
            write_units(db, {
                redirects.get(node, node): (*row[:2], redirects.get(row[2], row[2]), *row[3:])
                for node, row in displayed.items()
            })
            del displayed
            del raw
            actual = hashes(db)
            record = INDEX / 'hashes.json'
            if not record.exists():  # first build of a new target records its hashes
                record.write_text(json.dumps(actual, indent=2) + '\n')
            if actual != json.loads(record.read_text()):
                raise ValueError(f'Build record mismatch: {actual}')
            print(json.dumps(actual, indent=2))
        shutil.copyfile(INITIAL / 'uses.bin', temp / 'uses.bin')
        os.replace(temp / 'uses.bin', INDEX / 'uses.bin')
        os.replace(temp / 'index.sqlite', INDEX / 'index.sqlite')


if __name__ == '__main__':
    rebuild()
