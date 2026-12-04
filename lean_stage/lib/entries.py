"""Theorem-library entries to re-prove in Lean (LIB runs): every appendix entry of level 1 (routine, proved in the
appendix) or level 2 (worth naming) written by a live unit. Level 0 (cited literature/Mathlib) and bookkeeping
are excluded. A unit's appendix is read from the store of the run that wrote it (lean_groups*.json), units outside
the groups from TR3, then TR2. One record per Lean name; when several units prove the same entry the longest proof
is kept and the other owners are listed. usage: entries.py OUT.json"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json, sqlite3, sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[2]
GROUPS = [Path(f'{WORK}/lean_groups.json'), Path(f'{WORK}/lean_groups2.json')]


def stores():
    return {r: sqlite3.connect(f'file:{REPO}/runs/{r}/store.sqlite?mode=ro', uri=True) for r in ('TR2', 'TR3')}


def live_units(db):
    return [u for u, st, k in db.execute("SELECT id,status,coalesce(record->>'kind','') FROM units")
            if st in ('skeleton', 'passed', 'lean_open', 'active') and k != 'section']


def collect():
    dbs = stores()
    group = {}
    for path in GROUPS:
        for run, units in json.loads(path.read_text()).items():
            group.update(dict.fromkeys(units, run))
    out = {}
    for uid in live_units(dbs['TR3']):
        for run in [group[uid]] if uid in group else ['TR3', 'TR2']:
            rows = dbs[run].execute('SELECT name,level,statement,proof,reason FROM appendix_results '
                                    'WHERE unit=? AND level IN (1,2)', (uid,)).fetchall()
            if rows or uid in group:
                break
        for name, level, statement, proof, reason in rows:
            rec = out.get(name)
            if rec is None or len(proof) > len(rec['proof']):
                owners = (rec['owners'] if rec else []) + [uid]
                out[name] = dict(name=name, level=level, owner=uid, run=run, statement=statement, proof=proof,
                                 reason=reason, owners=sorted(set(owners)))
            else:
                rec['owners'] = sorted(set(rec['owners'] + [uid]))
    return sorted(out.values(), key=lambda r: r['name'])


if __name__ == '__main__':
    entries = collect()
    Path(sys.argv[1]).parent.mkdir(parents=True, exist_ok=True)
    Path(sys.argv[1]).write_text(json.dumps(entries, ensure_ascii=False, indent=1) + '\n')
    from collections import Counter
    print(len(entries), dict(Counter(e['level'] for e in entries)))
