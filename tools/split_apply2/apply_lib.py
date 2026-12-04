"""Helpers for the split_apply2 application (2026-11-29) (see CHANGES.md). Every write takes the run's dispatch.lock;
originals are in split_apply2/backup/ (taken before any edit)."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import REPO, WORK  # machine paths: py/rhpaths.py
import contextlib, fcntl, json, sqlite3
from pathlib import Path

LOG = Path(f'{WORK}/split_apply2/edits.jsonl')


@contextlib.contextmanager
def locked(run):
    with open(REPO / 'runs' / run / 'dispatch.lock', 'a') as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def state_path(run, uid):
    return REPO / 'runs' / run / 'units' / uid / 'state.json'


def load(run, uid):
    return json.loads(state_path(run, uid).read_text())


def save(run, uid, s):
    p = state_path(run, uid)
    p.parent.mkdir(parents=True, exist_ok=True)
    t = p.with_suffix('.json.tmp')
    t.write_text(json.dumps(s, ensure_ascii=False, indent=2) + '\n')
    t.replace(p)


def render_appendix(appendix):
    """Copy of pipeline.render_appendix (lang en)."""
    parts = ['## Appendix']
    for index, entry in enumerate(appendix, 1):
        head = (f'### A.{index} (level {entry["level"]}: {entry["reason"]})' if entry['level'] >= 1
                else f'### A.{index} (level 0, cited)')
        tail = (f'*Proof.* {entry["proof"]}' if entry['level'] >= 1 and entry['proof'].strip()
                else f'*Proved elsewhere:* {entry["reason"]}' if entry['level'] >= 1
                else f'*Cited:* {entry["reason"]}')
        parts.append(f'{head}\n\n{entry["statement"]}\n\n{tail}')
    return '\n\n'.join(parts)


def write_paper(run, uid, editor):
    app = editor.get('appendix')
    (REPO / 'runs' / run / 'units' / uid / 'paper.md').write_text(
        editor['paper'] + ('\n\n' + render_appendix(app) if app else ''))
    if app:
        (REPO / 'runs' / run / 'units' / uid / 'appendix.json').write_text(json.dumps(app, ensure_ascii=False, indent=1))


def editors(s):
    out = [s['confirmed']['editor']]
    if (s.get('closing') or {}).get('confirmed'):
        out.append(s['closing']['confirmed']['editor'])
    return out


def plans(s):
    out = [s['confirmed']['plan']]
    if (s.get('closing') or {}).get('confirmed'):
        out.append(s['closing']['confirmed']['plan'])
    return out


def insert_after(text, anchor, new, field):
    assert text.count(anchor) == 1, (field, anchor[:60], text.count(anchor))
    return text.replace(anchor, anchor + new, 1)


def edit_unit(run, uid, *, plan_fn=None, editor_fn=None, note='', detail=None):
    """Apply plan_fn(plan) / editor_fn(editor) (in place) to confirmed and closing copies; rewrite paper.md and
    the store records (all runs' stores that hold the unit), writing only the plan/editor fields that changed."""
    with locked(run):
        s = load(run, uid)
        before = json.dumps(s, sort_keys=True)
        pl0 = json.loads(json.dumps((s.get('closing') or {}).get('confirmed', {}).get('plan') or s['confirmed']['plan']))
        for p in plans(s):
            plan_fn and plan_fn(p)
        for e in editors(s):
            editor_fn and editor_fn(e)
        if json.dumps(s, sort_keys=True) == before:
            return False
        save(run, uid, s)
        ed = (s.get('closing') or {}).get('confirmed', {}).get('editor') or s['confirmed']['editor']
        pl = (s.get('closing') or {}).get('confirmed', {}).get('plan') or s['confirmed']['plan']
        changed = [k for k in ('core_idea', 'proof_outline', 'children', 'precise_statement', 'statement') if pl.get(k) != pl0.get(k)]
        if editor_fn:
            write_paper(run, uid, ed)
    stores = []
    for r in ('TR2', 'TR3'):
        with locked(r):
            db = sqlite3.connect(REPO / 'runs' / r / 'store.sqlite', timeout=600)
            row = db.execute('SELECT record FROM units WHERE id=?', (uid,)).fetchone()
            if row:
                rec = json.loads(row[0])
                for k in changed:
                    if k in rec:
                        rec[k] = pl[k]
                if editor_fn and r == run:
                    rec['paper_proof'] = ed['paper']
                db.execute('UPDATE units SET record=? WHERE id=?', (json.dumps(rec, ensure_ascii=False), uid))
                db.commit(); stores.append(r)
            db.close()
    with open(LOG, 'a') as fh:
        fh.write(json.dumps(dict(run=run, unit=uid, note=note, plan_fields=changed, paper=bool(editor_fn), stores=stores,
                                 **(detail or {})), ensure_ascii=False) + '\n')
    return True
