"""Look for known results in the decomposition queue or among established branches."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import fcntl
import json
import sqlite3
from time import time_ns

from jsonschema import ValidationError

from dependency_stats import exclusive_sizes
import model_client
import nav
from pipeline import DISPATCH_READY, configure, dispatch_lock, existing_run, initial_state, park_known, read
from store import SECTION, Store
from watch import append, records, stamp

WAITING_CHANGED = 'Unit is no longer waiting for decomposition'
BRANCH_CHANGED = 'Unit no longer has an established branch with waiting descendants'


@contextmanager
def sweep_dispatch(run):
    with dispatch_lock(run), (run / 'run.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            # A V2-M scheduler holds both lifetime locks. An older scheduler
            # holds only run.lock and could dispatch from a stale queue.
            with (run / DISPATCH_READY).open('a') as ready:
                try:
                    fcntl.flock(ready, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    pass
                else:
                    raise RuntimeError('run.lock is held without V2-M scheduler support')
        yield


def waiting_state(run, unit):
    if unit['status'] != 'active' or unit['used_units']:
        return None
    return unstarted_state(run, unit['id'], {'arrive', 'split'})


def unstarted_state(run, uid, stages):
    directory = run / 'units' / uid
    path = directory / 'state.json'
    state = read(path) if path.exists() else initial_state()
    if (state.get('scheduler_started') or state['stage'] not in stages
            or any(state.get(key) is not None for key in ('plan', 'approved_plan', 'candidate'))):
        return None
    # A legacy checkpoint can predate the durable dispatch marker.
    if any(event['stage'] == state['stage'] and event['action'] == 'stage'
           for event in records(directory / 'events.jsonl')):
        return None
    return state


def descendants(db, uid):
    # A use of an existing unit does not change which branch created it.
    return dict(db.execute('''
        WITH RECURSIVE branch(id) AS (
            SELECT id FROM units WHERE parent=?
            UNION ALL SELECT units.id FROM branch JOIN units ON units.parent=branch.id
        )
        SELECT units.id, status FROM branch JOIN units USING(id) ORDER BY units.id
    ''', (uid,)))


def unstarted_descendants(run, branch):
    return (uid for uid, status in branch.items()
            if status == 'active' and unstarted_state(run, uid, {'arrive'}) is not None)


def established_candidate(run, unit, db):
    return (unit['id'] != 'U0' and unit['status'] == 'skeleton' and unit['kind'] != SECTION
            and any(unstarted_descendants(run, descendants(db, unit['id']))))


def candidates(run, min_lines, established=False):
    repo = Store()
    with repo.read() as db:
        root, = repo.unit('U0', db)['theorems']
        status = 'skeleton' if established else 'active'
        units = (repo.unit(uid, db) for uid, in db.execute('SELECT id FROM units WHERE status=?', (status,)))
        if established:
            waiting = [unit for unit in units if established_candidate(run, unit, db)]
        else:
            waiting = [unit for unit in units if waiting_state(run, unit) is not None]
    if not waiting:
        return []
    with nav.open_map(index=run / 'map', allow_lean=False) as proof:
        nodes = {unit['id']: proof.resolve(unit['theorems'][0]) for unit in waiting}
        sizes = exclusive_sizes(proof, proof.resolve(root), set(nodes.values()), run / 'dependency-statistics')
    ranked = [(uid, sizes[node]) for uid, node in nodes.items() if sizes[node] >= min_lines]
    return sorted(ranked, key=lambda item: (-item[1], item[0]))


def park_branch(run, unit, answer, db):
    """Withdraw descendants inside the same store transaction as the claim."""
    if unit['id'] == 'U0' or unit['status'] != 'skeleton':
        return None
    uid = unit['id']
    branch = descendants(db, uid)
    withdrawn = list(unstarted_descendants(run, branch))
    if not withdrawn:
        return None
    db.execute('''
        UPDATE units SET status='claimed_known', record=json_set(record,
            '$.known_claim', json(?), '$.known_claim_reason', ?, '$.branch_claim', json('true')) WHERE id=?
    ''', (json.dumps(answer['known_claim']), answer['reason'], uid))
    db.executemany('''
        UPDATE units SET status='withdrawn', record=json_set(record, '$.withdrawn_by', ?) WHERE id=?
    ''', ((uid, child) for child in withdrawn))
    for child in withdrawn:
        del branch[child]
    return dict(withdrawn=withdrawn, kept_descendants=branch)


def assess(run, uid, lines, lang, env, sweep_id, established=False):
    repo = Store()
    events = []
    decision = dict(time=stamp(), unit=uid, exclusive_lines=lines, events=events)
    if established:
        decision['mode'] = 'established'
    try:
        with sweep_dispatch(run), repo.read() as db:
            unit = repo.unit(uid, db)
            eligible = (established_candidate(run, unit, db) if established
                        else waiting_state(run, unit) is not None)
            real_parent = repo.real_parent(uid, db) if eligible else None
            parent = repo.unit(real_parent, db) if real_parent else None
            if eligible and established:
                children = [' '.join((child['statement'] or '').split())
                            for child in map(lambda cid: repo.unit(cid, db), repo.unit_children(uid, db))
                            if child['status'] != 'draft']
        if not eligible:
            decision.update(status='skipped', skip_reason=BRANCH_CHANGED if established else WAITING_CHANGED)
        else:
            theorem, = unit['theorems']
            with nav.open_map(index=run / 'map', allow_lean=False) as proof:
                statement, = proof.statements([theorem])
            if not statement['text'] or not statement['file']:
                raise ValueError(f'No indexed Lean signature or module for {theorem}')
            payload = dict(statement=unit['statement'], precise_statement=unit['precise_statement'],
                           lean_signature=statement['text'],
                           module_path=statement['file'].removesuffix('.lean').replace('/', '.'),
                           parent_statement=parent['statement'] if parent else None,
                           parent_role=unit['parent_role'] if parent else None, exclusive_lines=lines)
            if established:
                payload.update(core_idea=unit['core_idea'], children=children)

            def event(action, summary, **data):
                events.append(dict(time=stamp(), action=action, summary=summary, **data))

            sandbox = model_client.sandbox_path(run, uid, 'claim')
            answer = model_client.research('claim', payload, sandbox, lang, env, event, f'claim-{sweep_id}')
            decision.update(answer)
            if not answer['known']:
                decision['status'] = 'not_known'
    except (OSError, RuntimeError, ValueError, ValidationError, sqlite3.Error) as error:
        message = str(error).partition('\n')[0] or type(error).__name__
        decision.update(status='error', error=message)
    return decision if established else finish_decision(run, decision, established=False)


def finish_decision(run, decision, *, established):
    if 'status' not in decision:
        repo, uid = Store(), decision['unit']
        try:
            with sweep_dispatch(run), repo.connect() as db:
                current = repo.unit(uid, db)
                if established:
                    changes = park_branch(run, current, decision, db)
                else:
                    state = waiting_state(run, current)
                    changes = None
                    if state is not None:
                        park_known(run, uid, state, decision['known_claim'], decision['reason'], db)
                        changes = {}
            if changes is None:
                decision.update(status='skipped', skip_reason=BRANCH_CHANGED if established else WAITING_CHANGED)
            else:
                decision.update(status='claimed_known', **changes)
        except (OSError, RuntimeError, ValueError, sqlite3.Error) as error:
            message = str(error).partition('\n')[0] or type(error).__name__
            decision.update(status='error', error=message)
    append(run / 'claim_sweep.jsonl', decision)
    return decision


def execute(run_name, parallel=1, min_lines=0, limit=None, *, established=False):
    run = existing_run(run_name)
    with (run / 'claim-sweep.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with sweep_dispatch(run):
            lang = read(run / 'manifest.json')['lang']
            env = configure(run)
        sweep_id = time_ns()
        with ThreadPoolExecutor(max_workers=parallel) as pool:
            jobs = [pool.submit(assess, run, uid, size, lang, env, sweep_id, established)
                    for uid, size in candidates(run, min_lines, established)[:limit]]
            if established:
                # A nested branch may finish its model call first. Apply decisions
                # in ranked order so its ancestor can cite the larger branch.
                return [finish_decision(run, job.result(), established=True) for job in jobs]
            return [job.result() for job in jobs]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run')
    parser.add_argument('--established', action='store_true', help='Review established branches with waiting descendants')
    parser.add_argument('--parallel', type=int, default=1)
    parser.add_argument('--min-lines', type=int, default=0)
    parser.add_argument('--limit', type=int)
    args = parser.parse_args()
    if args.parallel < 1 or args.min_lines < 0 or args.limit is not None and args.limit < 0:
        parser.error('Parallelism must be positive and limits must be nonnegative')
    try:
        decisions = execute(args.run, args.parallel, args.min_lines, args.limit, established=args.established)
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f'{error}\n')
    for decision in decisions:
        detail = decision.get('error') or decision.get('skip_reason') or decision['reason']
        print(f'{decision["unit"]} ({decision["exclusive_lines"]} lines) {decision["status"]} — {detail}')
    if any(decision['status'] == 'error' for decision in decisions):
        parser.exit(1)


if __name__ == '__main__':
    main()
