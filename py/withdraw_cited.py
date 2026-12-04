"""Stop work in progress under cited branches (V2-U).

A branch whose root is cited (status claimed_known / known_confirmed, including V2-O branch
claims and V2-R cite_known) is cited as a whole. For every cited unit X this withdraws the
descendants (tree parent, through section nodes) that are still `active`, started or not,
including paused ones: status `withdrawn`, withdrawn_by=X, withdrawn_reason="cited branch".
A started descendant's checkpoint moves to the terminal stage `withdrawn`; its previous state is
kept in state.withdrawn_prev.json. Established, merged, deduped, cited or draft descendants are
only logged. The search does not descend into another cited unit: that unit owns its branch.

X itself gets a `literature_difference` note summarizing how the project's statement differs from
the cited source, taken from the verifier's mismatch notes or the claim's reason (no model call).

Writes follow the V2-M/O/R protocol: the dispatch lock with the run-lock check, one short
BEGIN IMMEDIATE transaction per cited branch. A worker that is mid-call on a withdrawn unit
re-checks the store before every checkpoint and close and stops (pipeline.Unit.stop_if_withdrawn).
Every change is journaled with the previous rows and file contents, so --revert restores exactly.
--apply is idempotent; running it again also re-terminalizes a checkpoint that a worker started
before this code (no re-check) overwrote after the withdrawal.
"""
import argparse
import json
from pathlib import Path
import re

from claim_sweep import sweep_dispatch, unstarted_state
from pipeline import WITHDRAWN_PREV, configure, read, save
from restructure import locate_run
from store import SECTION, Store
from watch import append, records, stamp

CITED = ('claimed_known', 'known_confirmed', 'known')
KEPT = {'skeleton', 'passed', 'lean_open', 'merged', 'deduped', 'draft', 'withdrawn'} | set(CITED)
REASON = 'cited branch'
JOURNAL = 'withdraw_cited_journal.jsonl'
NOTE_LABEL = 'difference from the literature'
NOTE_LIMIT = 420
FAILED = re.compile(r'^\s*Verifier attempt failed', re.I)
NO_MISMATCH = re.compile(r'^\s*(无|none|no(ne)?\s+(mismatch|difference)s?\.?|n/?a)\s*[。.]?\s*$', re.I)


# ---------------------------------------------------------------- literature difference

def shorten(text, limit=NOTE_LIMIT):
    text = ' '.join(str(text).split())
    if len(text) <= limit:
        return text
    sentences = re.split(r'(?<=[.;。；])\s+', text)
    kept = ''
    for sentence in sentences:
        if len(kept) + len(sentence) + 1 > limit:
            break
        kept = f'{kept} {sentence}'.strip()
    return kept or text[:limit - 1].rstrip() + '…'


def literature_difference(record):
    """The latest real verifier mismatch notes (current verification, then history newest first);
    failing that the claim's reason, failing that the bare citation."""
    attempts = [record.get('known_verification') or {}, *reversed(record.get('known_verification_history') or [])]
    for verification in attempts:
        mismatch = verification.get('mismatch_notes')
        if isinstance(mismatch, list):
            mismatch = ' '.join(map(str, mismatch))
        if not mismatch or FAILED.match(mismatch):
            continue  # a failed verifier attempt says nothing about the statement
        text = 'The verifier recorded no difference.' if NO_MISMATCH.match(mismatch) else mismatch
        return dict(label=NOTE_LABEL, verdict=verification.get('verdict'),
                    source='known_verification' + ('' if verification is attempts[0] else '_history')
                    + '.mismatch_notes', text=shorten(text))
    verdict = attempts[0].get('verdict')
    if record.get('known_claim_reason'):
        return dict(label=NOTE_LABEL, verdict=verdict, source='known_claim_reason',
                    text=shorten(record['known_claim_reason']))
    claim = record.get('known_claim') or {}
    cited = ', '.join(str(claim[key]) for key in ('citation', 'theorem_ref') if claim.get(key))
    return dict(label=NOTE_LABEL, verdict=verdict, source='known_claim' if cited else None,
                text=shorten(f'No verifier comparison or claim reason recorded; cited as {cited}.' if cited
                             else 'No verifier comparison, claim reason or citation recorded.'))


# ---------------------------------------------------------------- branch scan

def branch(db, root):
    """(uid, status, record) below `root` in the tree, through sections, stopping at cited units."""
    found, frontier = [], [root]
    while frontier:
        parent = frontier.pop()
        for uid, status, record in db.execute(
                'SELECT id,status,record FROM units WHERE parent=? ORDER BY id', (parent,)).fetchall():
            record = json.loads(record)
            if status in CITED:
                found.append((uid, status, record))  # its own branch
                continue
            if record.get('kind') != SECTION:
                found.append((uid, status, record))
            frontier.append(uid)
    return sorted(found, key=lambda row: [(int(part.lstrip('is') or 0) if part.lstrip('is').isdigit() else 0, part)
                                          for part in row[0].split('.')[1:]])


def started(run, uid):
    return unstarted_state(run, uid, {'arrive'}) is None


def state_paths(run, uid):
    directory = run / 'units' / uid
    return directory / 'state.json', directory / WITHDRAWN_PREV


def text_or_none(path):
    return path.read_text() if path.exists() else None


def terminal(state, owner):
    return state | dict(stage='withdrawn', withdrawn_prev_stage=state.get('stage'), withdrawn_by=owner,
                        withdrawn_reason=REASON)


class Change:
    """Previous unit rows and file contents of everything one branch transaction touches."""

    def __init__(self, run, db, dry_run):
        self.run, self.db, self.dry_run = run, db, dry_run
        self.before, self.files = {}, {}

    def row(self, uid):
        return list(self.db.execute('SELECT status,record FROM units WHERE id=?', (uid,)).fetchone())

    def update(self, uid, status, record):
        self.before.setdefault(uid, self.row(uid))
        self.db.execute('UPDATE units SET status=?,record=? WHERE id=?', (status, json.dumps(record), uid))

    def write(self, path, data):
        self.files.setdefault(str(path), text_or_none(path))
        if not self.dry_run:
            save(path, data)

    def undo_files(self):
        for name, text in self.files.items():
            restore_file(name, text)

    def entry(self, **fields):
        return dict(time=stamp(), **fields, before=self.before,
                    after={uid: self.row(uid) for uid in self.before},
                    files={name: dict(before=text, after=text_or_none(Path(name)))
                           for name, text in self.files.items()})


def restore_file(name, text):
    path = Path(name)
    if text is None:
        path.unlink(missing_ok=True)
    else:
        temp = path.with_suffix(path.suffix + '.tmp')
        temp.write_text(text)
        temp.replace(path)


def withdraw_branch(run, change, uid, status, record):
    """Apply (or, in a dry run, plan) the withdrawal under one cited unit inside `change.db`."""
    db = change.db
    note = literature_difference(record)
    result = dict(cited=uid, cited_status=status, branch_claim=bool(record.get('branch_claim')),
                  literature_difference=note, withdrawn=[], resynced=[], kept={})
    if record.get('literature_difference') != note:
        change.update(uid, status, record | dict(literature_difference=note))
    for child, child_status, child_record in branch(db, uid):
        if child_status == 'withdrawn' and child_record.get('withdrawn_by') == uid \
                and child_record.get('withdrawn_reason') == REASON:
            # Already withdrawn here; a pre-V2-U worker may have overwritten the terminal checkpoint.
            path, previous = state_paths(run, child)
            if path.exists() and (state := read(path)).get('stage') != 'withdrawn':
                if not previous.exists():
                    change.write(previous, state)
                change.write(path, terminal(state, uid))
                result['resynced'].append(child)
            continue
        if child_status != 'active':
            result['kept'][child] = child_status if child_status in KEPT else f'{child_status} (unknown)'
            continue
        path, previous = state_paths(run, child)
        state = read(path) if path.exists() else None
        is_started = started(run, child)
        result['withdrawn'].append(dict(unit=child, started=is_started,
                                        stage=state.get('stage') if state else None))
        change.update(child, 'withdrawn', child_record | dict(withdrawn_by=uid, withdrawn_reason=REASON))
        if is_started and state is not None:
            change.write(previous, state)
            change.write(path, terminal(state, uid))
    return result


def cited_units(db):
    marks = ','.join('?' * len(CITED))
    return [row[0] for row in db.execute(
        f"SELECT id FROM units WHERE status IN ({marks}) AND coalesce(record->>'kind','')<>'section' ORDER BY id",
        CITED)]


def apply(run_name, dry_run=False):
    run = locate_run(run_name)
    configure(run)
    repo = Store()
    with repo.read() as db:
        targets = cited_units(db)
    results = []
    for uid in targets:
        # One short transaction per cited branch; the status is re-read inside the lock.
        with sweep_dispatch(run), repo.connect() as db:
            row = db.execute('SELECT status,record FROM units WHERE id=?', (uid,)).fetchone()
            if row is None or row[0] not in CITED:
                results.append(dict(cited=uid, skipped=f'no longer cited ({row and row[0]})'))
                continue
            change = Change(run, db, dry_run)
            try:
                result = withdraw_branch(run, change, uid, row[0], json.loads(row[1]))
                if dry_run:
                    db.rollback()
                elif change.before or change.files:
                    append(run / JOURNAL, change.entry(id=f'{uid}@{stamp()}', **result))
            except BaseException:
                change.undo_files()
                raise
        results.append(result)
    return results


# ---------------------------------------------------------------- revert

def revert(run_name):
    """Undo every journaled, not yet reverted entry, newest first."""
    run = locate_run(run_name)
    configure(run)
    rows = records(run / JOURNAL) if (run / JOURNAL).exists() else []
    reverted_ids = {row['revert'] for row in rows if 'revert' in row}
    pending = [row for row in rows if 'revert' not in row and row['id'] not in reverted_ids]
    if not pending:
        raise ValueError('No applied withdrawal to revert')
    repo, done = Store(), []
    for row in reversed(pending):
        drift = []
        with sweep_dispatch(run), repo.connect() as db:
            for uid, before in row['before'].items():
                current = list(db.execute('SELECT status,record FROM units WHERE id=?', (uid,)).fetchone())
                if current != row['after'][uid]:
                    drift.append(uid)
                db.execute('UPDATE units SET status=?,record=? WHERE id=?', (*before, uid))
            for name, texts in row['files'].items():
                if text_or_none(Path(name)) != texts['after']:
                    drift.append(name)
                restore_file(name, texts['before'])
            append(run / JOURNAL, dict(time=stamp(), revert=row['id'], drift=drift))
        done.append((row['id'], drift))
    return done


# ---------------------------------------------------------------- report

def report(results, dry_run):
    verb = 'would withdraw' if dry_run else 'withdrew'
    lines, total_started, total_waiting = [], 0, 0
    for result in results:
        if 'skipped' in result:
            lines.append(f"{result['cited']}: skipped, {result['skipped']}")
            continue
        started_units = [w['unit'] for w in result['withdrawn'] if w['started']]
        waiting = [w['unit'] for w in result['withdrawn'] if not w['started']]
        total_started += len(started_units)
        total_waiting += len(waiting)
        if not (result['withdrawn'] or result['resynced']):
            continue
        kept = {}
        for status in result['kept'].values():
            kept[status] = kept.get(status, 0) + 1
        lines.append(f"{result['cited']} ({result['cited_status']}): {verb} {len(result['withdrawn'])} "
                     f"(started {len(started_units)}, not started {len(waiting)})"
                     + (f", resynced {len(result['resynced'])}" if result['resynced'] else '')
                     + (f"; kept {kept}" if kept else ''))
        if started_units:
            stages = {w['unit']: w['stage'] for w in result['withdrawn'] if w['started']}
            lines.append('    started: ' + ', '.join(f'{u} [{stages[u]}]' for u in started_units))
    noted = sum(1 for r in results if 'literature_difference' in r)
    lines.append(f'TOTAL {verb} {total_started + total_waiting} units (started {total_started}, '
                 f'not started {total_waiting}) under {len(results)} cited units; '
                 f'{noted} literature-difference notes')
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('run')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--dry-run', action='store_true')
    mode.add_argument('--apply', action='store_true')
    mode.add_argument('--revert', action='store_true')
    args = parser.parse_args()
    try:
        if args.revert:
            for entry, drift in revert(args.run):
                print(f'reverted {entry}' + (f' (changed since: {", ".join(drift)})' if drift else ''))
        else:
            print(report(apply(args.run, dry_run=args.dry_run), args.dry_run))
    except (ValueError, RuntimeError, OSError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
