"""Snapshot a live skeleton run into a new run directory for --stage write.

Mirrors the sk1w method (v2next REPORT_N.md): read-only SQLite snapshots (backup API)
of store.sqlite and map/index.sqlite, then copies of map/uses.bin, manifest.json,
dependency-statistics/ and units/. The source run is only read. alarms.jsonl starts
empty; the priority list is not copied (write stage queues by importance).

usage: python3 lean_stage/make_copy.py SRC_RUN DST_RUN
"""
import shutil
import sqlite3
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
src, dst = BASE / 'runs' / sys.argv[1], BASE / 'runs' / sys.argv[2]
if dst.exists():
    sys.exit(f'{dst} exists')
dst.mkdir()
(dst / 'map').mkdir()


def snapshot(source, target):
    with sqlite3.connect(f'file:{source}?mode=ro', uri=True, timeout=600) as ro, sqlite3.connect(target) as out:
        ro.backup(out)
        check = out.execute('PRAGMA quick_check').fetchone()[0]
    print(target.name, check)
    if check != 'ok':
        sys.exit('quick_check failed')


snapshot(src / 'store.sqlite', dst / 'store.sqlite')
snapshot(src / 'map' / 'index.sqlite', dst / 'map' / 'index.sqlite')
shutil.copy2(src / 'map' / 'uses.bin', dst / 'map' / 'uses.bin')
shutil.copy2(src / 'manifest.json', dst / 'manifest.json')
shutil.copytree(src / 'dependency-statistics', dst / 'dependency-statistics')
shutil.copytree(src / 'units', dst / 'units')
for name in ('alarms.jsonl', 'alarms.lock', 'dispatch.lock', 'dispatch-ready.lock', 'run.lock', 'stacks.txt'):
    (dst / name).touch()
print('copied', sum(1 for _ in (dst / 'units').iterdir()), 'unit directories')
