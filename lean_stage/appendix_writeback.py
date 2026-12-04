"""REVIEW_TASK step 4: write every written unit's transcription appendix into the shared theorem
library (store.appendix_results) of every writer run, so later writers cite instead of re-prove.

Sources: runs/{TR2,TR3}/units/*/state.json (confirmed.editor.appendix; a unit is taken from the run
where it was written), then runs/TR1 for units not written there.
Review outcomes (step 2/3) come from lean_stage/appendix_reviews.json:
  {unit: {"entries": {name: {"level": int, "key": bool, "reason": str}}}}  -> review='reviewed'.
Idempotent; uses the store API (BEGIN IMMEDIATE, 600 s timeout), safe while pipelines run.
usage: python3 -B lean_stage/appendix_writeback.py [--loop SECONDS]
"""
import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'py'))
from rhconfig import CODE, cfg  # noqa: E402  config.env (paths, accounts)
B = cfg('RH_WORK')  # campaign state: lean_stage/ state files, run logs
RUNS_DIR = cfg('RH_RUNS')
import store  # noqa: E402

WRITERS = [f'{RUNS_DIR}/TR2', f'{RUNS_DIR}/TR3']
SOURCES = WRITERS + [f'{RUNS_DIR}/TR1']
REVIEWS = f'{B}/lean_stage/appendix_reviews.json'
LOG = f'{B}/lean_stage/appendix_writeback.log'


def read(path):
    try:
        return json.load(open(path))
    except (OSError, ValueError):
        return None


def collect():
    units = {}
    for run in SOURCES:
        for path in sorted(glob.glob(f'{run}/units/*/state.json')):
            uid = path.split('/')[-2]
            s = read(path) or {}
            appendix = ((s.get('confirmed') or {}).get('editor') or {}).get('appendix')
            if appendix and uid not in units and s.get('stage') in ('paused', 'done', 'back', 'close',
                                                                      'lean', 'lean_editor', 'verify'):
                units[uid] = (run, appendix)
    reviews = read(REVIEWS) or {}
    rows = {}
    for uid, (run, appendix) in units.items():
        review = reviews.get(uid)
        for entry in appendix:
            entry = dict(entry)
            status = 'unreviewed'
            if review is not None:
                status = 'reviewed'
                entry.update({k: v for k, v in (review.get('entries', {}).get(entry['name']) or {}).items()
                              if k in ('level', 'key', 'reason')})
            rows[(entry['name'], uid)] = (entry, status)
    return rows


def sync():
    rows = collect()
    written = 0
    for run in WRITERS:
        if not os.path.exists(f'{run}/store.sqlite'):
            continue
        store.DB = __import__('pathlib').Path(f'{run}/store.sqlite')
        repo = store.Store()
        with repo.connect() as db:
            have = {(n, u): (lv, k, st, pr, rv) for n, u, lv, k, st, pr, rv in db.execute(
                'SELECT name,unit,level,key,statement,proof,review FROM appendix_results')}
            for (name, uid), (entry, status) in rows.items():
                now = (entry['level'], int(bool(entry.get('key'))), entry['statement'], entry.get('proof') or '', status)
                if have.get((name, uid)) != now:
                    repo.record_appendix(uid, [entry], review=status, db=db)
                    written += 1
    return len(rows), written


if __name__ == '__main__':
    period = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[1] == '--loop' else 0
    while True:
        try:
            total, written = sync()
            if written:
                with open(LOG, 'a') as f:
                    f.write(f'{time.strftime("%m-%d %H:%M:%S")} rows={total} written={written}\n')
        except Exception as error:  # never die in the loop
            with open(LOG, 'a') as f:
                f.write(f'{time.strftime("%m-%d %H:%M:%S")} ERROR {error!r}\n')
        if not period:
            break
        time.sleep(period)
