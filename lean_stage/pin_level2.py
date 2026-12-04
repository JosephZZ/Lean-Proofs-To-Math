"""REVIEW_TASK step 5: every ~20 newly reviewed units, pin the confirmed level-2 appendix entries
into each writer run's navigation map with the existing pin / local re-clustering (pin.pin_one,
pin.log_pin kind='appendix_level2').

Safety: the whole step runs inside the run store's write transaction (BEGIN IMMEDIATE), which every
map writer also holds; pins are applied to a copy of map/index.sqlite (journal mode delete) that is
swapped in with os.replace, so a navigating editor sees either the old or the new map, never a mix.
Logged to v2c/lean_stage/BOUNDARY_FINDINGS.md and lean_stage/pin_level2.log.
usage: python3 -B lean_stage/pin_level2.py [--loop SECONDS] [--every N] [--now]
"""
import argparse
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'py'))
from rhconfig import CODE, cfg  # noqa: E402  config.env (paths, accounts)
B = cfg('RH_WORK')  # campaign state: lean_stage/ state files, run logs
RUNS_DIR = cfg('RH_RUNS')
os.environ.setdefault('RH_V2_TARGET', 'compact')
import nav  # noqa: E402
import pin  # noqa: E402
import store  # noqa: E402

RUNS = [f'{RUNS_DIR}/TR2', f'{RUNS_DIR}/TR3']
REVIEWS = f'{B}/lean_stage/appendix_reviews.json'
STATE = f'{B}/lean_stage/pin_level2.json'
LOG = f'{B}/lean_stage/pin_level2.log'
FIND = f"{cfg('RH_REPORTS')}/BOUNDARY_FINDINGS.md"


def log(text):
    with open(LOG, 'a') as f:
        f.write(f'{time.strftime("%m-%d %H:%M:%S")} {text}\n')


def read(path, default):
    try:
        return json.load(open(path))
    except (OSError, ValueError):
        return default


def confirmed():
    """{name: unit} of reviewed level-2 entries that were kept."""
    out = {}
    for uid, review in sorted(read(REVIEWS, {}).items()):
        for name, entry in review.get('entries', {}).items():
            if entry.get('level') == 2:
                out.setdefault(name, uid)
    return out


def pin_run(run, wanted):
    index = Path(f'{run}/map')
    store.DB = Path(f'{run}/store.sqlite')
    nav.INDEX = pin.INDEX = index
    repo = store.Store()
    results, tmp = [], index / 'index.sqlite.pin.tmp'
    with repo.connect() as db:
        with closing_db(sqlite3.connect(index / 'index.sqlite')) as source, \
                closing_db(sqlite3.connect(tmp)) as copy:
            source.backup(copy)
        db.execute('ATTACH DATABASE ? AS proof_map', (tmp.as_uri() + '?mode=rw',))
        with pin.local_map(db, 'proof_map') as proof:
            pinned = {node for node, in db.execute('SELECT id FROM proof_map.forced_exit')}
            for name, uid in wanted.items():
                try:
                    node = proof.resolve(name)
                except ValueError as error:
                    results.append(dict(name=name, unit=uid, skipped=f'unresolved: {error}'))
                    continue
                if node in pinned:
                    results.append(dict(name=name, unit=uid, skipped='already pinned'))
                    continue
                pinned.add(node)
                scope, updated = pin.pin_one(proof, node, pinned)
                parent = repo.unit(uid, db)
                results.append(pin.log_pin(proof, node, parent, 'appendix_level2', scope, updated,
                                           role='review') | dict(unit=uid))
        # Editor-only write runs never write the map themselves; the commit (store lock released) and the
        # swap are back to back.
        db.commit()
        db.execute('DETACH DATABASE proof_map')
        if any('skipped' not in r for r in results):
            os.replace(tmp, index / 'index.sqlite')
        else:
            tmp.unlink()
    return results


class closing_db:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self.db

    def __exit__(self, *exc):
        self.db.close()


def step(every, now):
    state = read(STATE, dict(reviewed_at_last_pin=0, pinned={}))
    reviews = read(REVIEWS, {})
    if not now and len(reviews) - state['reviewed_at_last_pin'] < every:
        return
    wanted = {n: u for n, u in confirmed().items() if n not in state['pinned']}
    lines = [f'\n## MAP PIN ({time.strftime("%Y-%m-%d %H:%M")}, {len(reviews)} units reviewed, '
             f'{len(wanted)} newly confirmed level-2 entries)']
    for run in RUNS:
        if not wanted or not os.path.exists(f'{run}/map/index.sqlite'):
            continue
        results = pin_run(run, wanted)
        for r in results:
            line = (f'- {os.path.basename(run)} `{r["name"]}` (unit {r["unit"]}): ' +
                    (f'skipped, {r["skipped"]}' if 'skipped' in r else
                     f'pinned, scope {r["scope"]}, {r["updated_modules"]} modules re-clustered'))
            lines.append(line)
            log(line)
    for name, uid in wanted.items():
        state['pinned'][name] = uid
    state['reviewed_at_last_pin'] = len(reviews)
    json.dump(state, open(STATE, 'w'), indent=1)
    with open(FIND, 'a') as f:
        f.write('\n'.join(lines) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--loop', type=int, default=0)
    parser.add_argument('--every', type=int, default=20)
    parser.add_argument('--now', action='store_true')
    args = parser.parse_args()
    while True:
        try:
            step(args.every, args.now)
        except Exception as error:
            log(f'ERROR {error!r}')
        if not args.loop:
            break
        args.now = False
        time.sleep(args.loop)
