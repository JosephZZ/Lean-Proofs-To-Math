"""Render live pipeline progress and persist distinct alarms."""
import argparse
from collections import Counter
from contextlib import ExitStack, closing
from datetime import datetime, timezone
import fcntl
from functools import cache
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time

from coverage_progress import read_sizes
from dependency_stats import known_progress, known_progress_lines, restructure_progress, restructure_progress_lines
from nav import open_map, resolve_declaration
from rebuild import BASE

NAVIGATION_WARNINGS = {'repeated_nav', 'revisit', 'nav_refused', 'tool_attempt', 'nav_idle'}
NAVIGATION_CHECKS = {'nav', 'nav-fidelity', 'proposition', 'names'}
NAMED_NAV_COMMANDS = {'unit', 'find', 'stmt', 'def', 'proof', 'uses', 'usedby', 'path',
                      'providers', 'lib', 'unfold', 'door'}


def stamp():
    return datetime.now(timezone.utc).isoformat()


def records(path):
    if not path.exists():
        return []
    with path.open() as stream:
        return [json.loads(line) for line in stream if line.endswith('\n')]


def append(path, row):
    with path.open('a') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        stream.write(json.dumps(row, ensure_ascii=False) + '\n')
        stream.flush()
        os.fsync(stream.fileno())


def alive(pid):
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def sync_flags(run):
    path = run / 'store.sqlite'
    if not path.exists():
        return {}
    flags = {}
    with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='sync_needed'").fetchone():
            for unit, reference in db.execute('SELECT unit,reference FROM sync_needed ORDER BY unit,reference'):
                flags.setdefault(unit, []).append(reference)
    return flags


def door_counts(run):
    path = run / 'store.sqlite'
    if not path.exists():
        return {}
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='door_proposals'").fetchone():
            return {}
        return {unit: (proposed, accepted, applied) for unit, proposed, accepted, applied in db.execute("""
            SELECT unit,count(*),sum(status IN ('pending','applied')),sum(status='applied')
            FROM door_proposals GROUP BY unit
        """)}


def known_counts(run):
    path = run / 'store.sqlite'
    if not path.exists():
        return 0, 0, 0, 0, 0
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.execute('BEGIN')
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='known_folds'").fetchone():
            return 0, 0, 0, 0, 0
        if db.execute("SELECT 1 FROM units WHERE status='claimed_known'").fetchone():
            with open_map(allow_lean=False, index=run / 'map') as proof:
                return known_progress(db, proof, run / 'dependency-statistics')
        return known_progress(db)


def covered_lines(run):
    """The COVERED headline from the scheduler's cached queue sizes (refreshed every 20 minutes)."""
    data = read_sizes(run)
    if not data or 'covered' not in data:
        return []
    (lines, decls), (total, total_decls) = data['covered'], data['total']
    return [f'COVERED {100 * lines / max(total, 1):.1f}% lines, {100 * decls / max(total_decls, 1):.1f}% decls '
            f'(library/bookkeeping + cited + deduped; as of {data["computed_at"]})']


def inspect(run, now=None):
    now = now or datetime.now(timezone.utc)
    alarm_path = run / 'alarms.jsonl'
    alarm_path.touch(exist_ok=True)
    screen = []
    try:
        pid = int((run / 'pid').read_text())
    except (FileNotFoundError, ValueError):
        pid = None
    with (run / 'alarms.lock').open('a') as lock, ExitStack() as stack:
        fcntl.flock(lock, fcntl.LOCK_EX)
        known = {row['key'] for row in records(alarm_path)}
        index_path = run / 'map/index.sqlite'
        db = None
        if index_path.is_file():
            db = stack.enter_context(closing(sqlite3.connect(index_path.resolve().as_uri() + '?mode=ro', uri=True)))
        doors = door_counts(run)
        counts = known_counts(run)
        unit_statuses, restructured, restructure_counts = {}, {}, (0, 0, 0)
        if (run / 'store.sqlite').is_file():
            with closing(sqlite3.connect((run / 'store.sqlite').as_uri() + '?mode=ro', uri=True)) as units_db:
                unit_statuses = dict(units_db.execute("""
                    SELECT id,status FROM units WHERE status IN ('claimed_known','known_confirmed','known','withdrawn')
                """))
                restructured = {uid: (status, target) for uid, status, target in units_db.execute("""
                    SELECT id,status,CASE status WHEN 'deduped' THEN record->>'duplicate_of'
                                                 ELSE record->>'merged_into' END
                    FROM units WHERE status IN ('deduped','merged')
                """)}
                restructure_counts = restructure_progress(units_db)

        @cache
        def declaration_name(name, search):
            if name.startswith(('-', 'bucket:', 'bookkeeping:', 'known:')) or '\x00' in name:
                return None
            if db is None:
                return name
            try:
                return resolve_declaration(db, name)[1]
            except ValueError:
                return None if search else name
            except sqlite3.OperationalError:
                return name  # map briefly locked by a pin rebuild: keep the raw name

        for directory in sorted((run / 'units').glob('*')):
            uid = directory.name
            if uid in unit_statuses or uid in restructured:
                continue
            events = [(index, event) for index, event in enumerate(records(directory / 'events.jsonl'))
                      if event['stage'] != 'known_verify']
            if not events:
                continue
            proposed, accepted, applied = doors.get(uid, (0, 0, 0))
            door_progress = f'doors proposed={proposed} accepted={accepted} applied={applied}'

            def alarm(kind, index, detail):
                key = hashlib.sha256(json.dumps([uid, kind, index, detail], sort_keys=True).encode()).hexdigest()
                if key not in known:
                    append(alarm_path, dict(time=stamp(), unit=uid, kind=kind, detail=detail, key=key))
                    known.add(key)

            nav, visits = Counter(), Counter()
            notes = 0
            outputs, compiles, checks, gaps, reviews = {}, {}, {}, {}, {}
            seen_output = set()
            last_output_index, last_output = events[0]
            running_call = None
            for index, event in events:
                action, round_ = event['action'], event['round']
                if action in {'output', 'result', 'write', 'compile', 'note'}:
                    last_output_index, last_output = index, event
                if action in {'call_start', 'compile_start'}:
                    running_call = event
                elif action in {'call_end', 'compile'}:
                    running_call = None
                if action == 'nav':
                    role, args = event['role'], tuple(event['args'])
                    if args[0] == 'note':
                        continue
                    command = (role, args)
                    nav[command] += 1
                    if nav[command] == 2:
                        alarm('repeated_nav', index, command)
                    if args[0] in NAMED_NAV_COMMANDS:
                        names = {declaration_name(name, args[0] == 'find') for name in args[1:]}
                        for name in sorted(names - {None}):
                            visits[role, name] += 1
                            if visits[role, name] == 11:
                                alarm('revisit', index, (role, name))
                elif action == 'note':
                    notes += 1
                elif action == 'compile':
                    check = event.get('check', 'reconstructed')
                    signature = event.get('signature')
                    # Navigation-time checks (nav, nav-fidelity, proposition, names) are exploration
                    # steps inside one call, not a round's result: they never raise this alarm.
                    if (signature and check not in NAVIGATION_CHECKS
                            and checks.get((check, round_ - 1)) == signature):
                        alarm('repeated_lean_error', index, f'{check}: {event.get("first_error", signature)}')
                    checks[check, round_] = signature
                    if event.get('primary', True):
                        compiles[round_] = event
                elif action == 'output':
                    role = event['role']
                    previous = outputs.get(role)
                    signature = (role, event['digest'])
                    if (previous and previous['digest'] == event['digest'] and signature not in seen_output
                            and not event.get('successful_reconfirmation')
                            and not (role == 'plan_review' and event.get('decision') == 'approve')):
                        alarm('unchanged_output', index, role)
                        seen_output.add(signature)
                    outputs[role] = event
                    if role == 'plan_review':
                        reviews[round_] = event['decision']
                    if 'structural_gaps' in event:
                        gaps[round_] = f'structural={event["structural_gaps"]} detail={event["detail_gaps"]}'
                    elif 'gaps' in event:
                        gaps[round_] = f'gaps={event["gaps"]}'
                elif action == 'outside_read':
                    alarm('outside_read', index, event['path'])
                elif action in ('nav_refused', 'tool_attempt'):
                    alarm(action, index, event.get('path', ''))
                elif action == 'limit':
                    alarm(event['kind'], event.get('limit_id', index), event['summary'])
            _, last = events[-1]
            age = (now - datetime.fromisoformat(last_output['time'])).total_seconds() / 60
            call_age = ((now - datetime.fromisoformat(running_call['time'])).total_seconds() / 60
                        if running_call else None)
            state_path = directory / 'state.json'
            state = json.loads(state_path.read_text()) if state_path.exists() else {}
            stage = state.get('stage', last['stage'])
            active = stage not in {'done', 'paused', 'withdrawn'}
            if active and age >= 20 and (call_age is None or call_age > 60) and alive(pid):
                alarm('silent', last_output_index, last_output['stage'])
            if stage == 'done' and state.get('outcome') in {'skeleton', 'known'}:
                screen.append(f'{uid:12} done ({state["outcome"]})  notes={notes}  {door_progress}')
            elif stage == 'done':
                screen.append(f'{uid:12} done  notes={notes}  {door_progress}')
            if active or stage == 'paused':
                if stage == 'plan_review':
                    reviews.setdefault(state.get('review_round', 0) + 1, 'pending')
                progress = [*(f'P{n} {v}' for n, v in sorted(reviews.items())[-4:]),
                            *(f'I{n} {v}' for n, v in sorted(gaps.items())[-4:]),
                            *(f'L{n} errors={v["errors"]} sorries={v["sorries"]}'
                              for n, v in sorted(compiles.items())[-4:])]
                screen.append(f'{uid:12} {stage:14} round {last["round"]:2} '
                              f'{age:6.1f} min  notes={notes}  {door_progress}  {" | ".join(progress)}')
        for uid, status in sorted(unit_statuses.items()):
            if status == 'withdrawn':
                continue
            label = 'claimed_known (unconfirmed)' if status == 'claimed_known' else 'known_confirmed (cited, confirmed)'
            screen.append(f'{uid:12} {label}')
        for uid, (status, target) in sorted(restructured.items()):
            screen.append(f'{uid:12} ' + (f'deduped → {target}' if status == 'deduped' else f'merged into {target}'))
        alarms = records(alarm_path)
        pending_sync = sync_flags(run)
    return '\n'.join([f'{run.name} | {len(alarms)} alarms', *screen,
                      *covered_lines(run),
                      *known_progress_lines(*counts),
                      *restructure_progress_lines(*restructure_counts),
                      *(f'SYNC {uid}: {", ".join(names)}' for uid, names in pending_sync.items()),
                      *(f'ALARM {x["unit"]} {x["kind"]}: {x["detail"]}' for x in alarms[-10:])])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run')
    parser.add_argument('--once', action='store_true')
    parser.add_argument('--interval', type=float, default=5)
    args = parser.parse_args()
    run = BASE / 'runs' / args.run
    if run.parent != BASE / 'runs' or not (run / 'manifest.json').is_file():
        parser.error('Unknown run')
    while True:
        print(('' if args.once or not os.isatty(1) else '\033[2J\033[H') + inspect(run), flush=True)
        if args.once:
            return
        time.sleep(args.interval)


if __name__ == '__main__':
    main()
