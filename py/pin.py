"""Recompute local map exits and establish a unit with its pins."""
import argparse
import collections
import json
import logging
import mmap
import os
import sqlite3
from bisect import bisect_right
from contextlib import closing, contextmanager
from datetime import datetime, timezone

from coverage import reachable
from dependency_stats import declaration_names, dominated_declarations
from grouping import agglomerate, consumer_sets
from layout import K, TAU, layout, write_units
from nav import INDEX, Map, THEOREMS, close_map
import store as unit_store
from store import NAV_PRESENTATION_ROLES, Store

DOOR_MIN_LINES = 300
PROPOSAL_FIELDS = 'id,name,role,unit,time,status,reason,lines'
PIN_FIELDS = ('name', 'caller', 'caller_unit', 'time', 'kind', 'role', 'action', 'scope', 'updated_modules')


def regroup(proof, parent, pinned):
    dom = list(proof.query(
        'SELECT id,start,size,lines,own,raw FROM dom WHERE parent=? ORDER BY start', parent))
    starts = [row[1] for row in dom]
    sibling = set(row[0] for row in dom)
    direct = sibling.intersection(proof.neighbors(parent))
    lifted = collections.defaultdict(set)
    for target, *_ in dom:
        for user in proof.neighbors(target, True):
            if user == parent:
                continue
            row = proof.query('SELECT start FROM dom WHERE id=?', user).fetchone()
            if row:
                start, = row
                index = bisect_right(starts, start) - 1
                if index >= 0:
                    origin, first, size, *_ = dom[index]
                    if origin != target and start < first + size:
                        lifted[origin].add(target)
    weights = {node: (lines, own) for node, _, _, lines, own, _ in dom}
    consumers, tops, _ = consumer_sets([parent], {parent: sorted(sibling)}, {parent: direct},
                                       {parent: lifted}, pinned)
    groups, shared = agglomerate(parent, K, TAU, consumers, tops,
                                 {node: pair[0] for node, pair in weights.items()})
    raw_parent, = proof.query('SELECT raw FROM dom WHERE id=?', parent).fetchone()
    units = {}
    rows = [(exits, members, 'unit') for exits, members, _ in groups]
    rows.extend(([node], [node], 'shared') for node in shared)
    for exits, members, kind in rows:
        lines = sum(weights[node][0] for node in members)
        own = sum(weights[node][1] for node in members)
        units[exits[0]] = (tuple(exits), tuple(members), raw_parent, lines, own, kind, False)
    return {row[-1] for row in dom}, units


def ancestors(proof, unit):
    while unit is not None:
        yield unit
        unit, = proof.query('SELECT parent FROM unit WHERE id=?', unit).fetchone()


def affected_scope(proof, node, dom_parent):
    # A user outside the root's closure has no unit in this hierarchy.
    chain = list(ancestors(proof, proof.owner(node)))
    positions = {unit: index for index, unit in enumerate(chain)}
    common = 0
    users = {proof.owner(user) for user in proof.neighbors(node, True)}
    if dom_parent is not None:
        users.add(proof.owner(dom_parent))
    for unit in users - {None}:
        for ancestor in ancestors(proof, unit):
            if ancestor in positions:
                common = max(common, positions[ancestor])
                break
    return chain[common]


def raw_units(db, selection):
    query = f'''
        SELECT r.id,r.exits,r.parent,r.lines,r.own,r.kind,d.id,d.parent
        FROM ({selection}) ids JOIN raw_unit r ON r.id=ids.id
        JOIN dom d ON d.raw=r.id ORDER BY r.id,d.id
    '''
    raw, dom_parents = {}, {}
    for unit, exits, parent, lines, own, kind, member, dom_parent in db.execute(query):
        if unit not in raw:
            raw[unit] = (tuple(json.loads(exits)), [], parent, lines, own, kind, False)
            dom_parents[unit] = dom_parent
        raw[unit][1].append(member)
    return raw, dom_parents


def signature(units):
    return {unit: (row[0], frozenset(row[1]), *row[2:6]) for unit, row in units.items()}


def rebuild(proof, scope, old_groups, replacements, pins):
    db = proof.db
    boundary, total, kind = proof.query('SELECT parent,lines,kind FROM unit WHERE id=?', scope).fetchone()
    # The display subtree contains complete raw units, since layout only merges or buckets them.
    db.execute('DELETE FROM scope')
    db.execute('''
        INSERT INTO scope WITH RECURSIVE branch(id) AS (
            SELECT ? UNION ALL SELECT unit.id FROM branch JOIN unit ON unit.parent=branch.id
        ) SELECT id FROM branch
    ''', (scope,))
    raw, dom_parents = raw_units(db, '''
        SELECT DISTINCT d.raw AS id FROM scope s JOIN membership m ON m.unit=s.id
        JOIN dom d ON d.id=m.id
    ''')
    new_owners = {member: unit for unit, row in replacements.items() for member in row[1]}
    removed = {unit: raw.pop(unit) for unit in old_groups}
    for unit, row in list(raw.items()):
        if dom_parents[unit] in new_owners:
            raw[unit] = (*row[:2], new_owners[dom_parents[unit]], *row[3:])
    raw.update(replacements)
    raw_updates = {unit: row[2] for unit, row in raw.items()
                   if dom_parents.get(unit) in new_owners and unit not in replacements}

    # Re-root the local forest temporarily. An existing bucket is a permanent
    # boundary of this operation, even though it is absent in the raw tree.
    roots = [unit for unit, row in raw.items() if row[2] not in raw]
    local = raw.copy()
    if kind == 'bucket':
        local[scope] = ((), (), None, total, 0, 'bucket', False)
    for unit in roots:
        row = raw[unit]
        local[unit] = (*row[:2], scope if kind == 'bucket' else None, *row[3:])
    displayed = layout(local, pins, preserve={scope} if kind == 'bucket' else ())
    floor, = db.execute('SELECT min(id) FROM unit').fetchone()
    offset = min(0, floor) - 1
    redirects = {unit: unit + offset for unit in displayed if unit < 0 and unit != scope}
    displayed = {
        redirects.get(unit, unit): (*row[:2], boundary if row[2] is None else redirects.get(row[2], row[2]), *row[3:])
        for unit, row in displayed.items()
    }
    assert sum(row[3] for row in displayed.values() if row[2] == boundary) == total

    db.executemany('DELETE FROM raw_unit WHERE id=?', ((unit,) for unit in removed))
    write_units(db, replacements, raw=True)
    db.executemany('UPDATE raw_unit SET parent=? WHERE id=?',
                   ((parent, unit) for unit, parent in raw_updates.items()))
    db.executemany('UPDATE dom SET raw=? WHERE id=?',
                   ((unit, member) for member, unit in new_owners.items()))
    before = {exit_id for row in removed.values() for exit_id in row[0]}
    after = {exit_id for row in replacements.values() for exit_id in row[0]}
    db.executemany('INSERT OR REPLACE INTO exit_override VALUES (?,?)',
                   ((node, int(node in after)) for node in before ^ after))
    db.execute('DELETE FROM membership WHERE unit IN (SELECT id FROM scope)')
    db.execute('DELETE FROM unit WHERE id IN (SELECT id FROM scope)')
    write_units(db, displayed)
    return len(displayed)


def pin_one(proof, node, pins, *, unpin=False):
    dom_parent, owner = proof.query('SELECT parent,raw FROM dom WHERE id=?', node).fetchone()
    scope = affected_scope(proof, node, dom_parent)
    old_groups, replacements = set(), {}
    if dom_parent is not None:
        old_groups, replacements = regroup(proof, dom_parent, pins)
        db = proof.db
        db.execute('DELETE FROM groups')
        db.executemany('INSERT INTO groups VALUES (?)', ((unit,) for unit in old_groups))
        old, _ = raw_units(db, 'SELECT id FROM groups')
        if signature(old) == signature(replacements):
            old_groups, replacements = set(), {}

    # An unchanged natural exit needs relayout only if compression previously
    # merged its raw unit with another one.
    merged = proof.owner(node) != owner or proof.query('''
        SELECT unit.own != raw_unit.own OR
            (SELECT count(*) FROM membership WHERE membership.unit=unit.id) !=
            (SELECT count(*) FROM dom WHERE raw=raw_unit.id)
        FROM unit JOIN raw_unit USING (id) WHERE unit.id=?
    ''', owner).fetchone()[0]
    updated = rebuild(proof, scope, old_groups, replacements, pins) if old_groups or merged or unpin else 0
    return scope, updated


@contextmanager
def local_map(db, schema):
    db.execute('CREATE TEMP TABLE scope(id INTEGER PRIMARY KEY)')
    db.execute('CREATE TEMP TABLE groups(id INTEGER PRIMARY KEY)')
    with (INDEX / 'uses.bin').open('rb') as packed, mmap.mmap(
            packed.fileno(), 0, access=mmap.ACCESS_READ) as graph:
        proof = Map(db, graph, schema=schema)
        stat = os.fstat(packed.fileno())
        proof.graph_key = f'{stat.st_dev}-{stat.st_ino}-{stat.st_size}-{stat.st_mtime_ns}'
        try:
            yield proof
        finally:
            close_map(proof)


def writable_map(db):
    db.execute('ATTACH DATABASE ? AS proof_map', ((INDEX / 'index.sqlite').as_uri() + '?mode=rw',))
    return local_map(db, 'proof_map')


def pin_history(proof):
    has_log = proof.has_pin_log()
    legacy = """
        SELECT decl.name, caller, NULL, time, 'unit', NULL, 'pin', NULL, NULL
        FROM forced_exit JOIN decl USING(id)
    """
    if has_log:
        legacy += """
            WHERE NOT EXISTS (SELECT 1 FROM pin_log
                              WHERE node=forced_exit.id AND pin_log.time=forced_exit.time AND action='pin')
        """
    history = [dict(zip(PIN_FIELDS, row)) for row in proof.query(legacy + ' ORDER BY time')]
    if has_log:
        columns = ','.join(f'pin_log.{field}' for field in PIN_FIELDS[1:])
        history.extend(dict(zip(PIN_FIELDS, row)) for row in proof.query(f"""
            SELECT decl.name,{columns} FROM pin_log JOIN decl ON decl.id=pin_log.node ORDER BY pin_log.id
        """))
    return history


def log_pin(proof, node, parent, kind, scope, updated, *, role=None, action='pin'):
    db = proof.db
    db.execute("""
        CREATE TABLE IF NOT EXISTS proof_map.pin_log(
            id INTEGER PRIMARY KEY, node INTEGER NOT NULL, caller TEXT NOT NULL, caller_unit TEXT NOT NULL,
            time TEXT NOT NULL, kind TEXT NOT NULL, role TEXT, action TEXT NOT NULL,
            scope TEXT, updated_modules INTEGER NOT NULL)
    """)
    db.execute('CREATE INDEX IF NOT EXISTS proof_map.pin_log_node ON pin_log(node,time)')
    when = datetime.now(timezone.utc).isoformat()
    caller = parent['theorems'][0]
    label = proof.label(scope)
    if action == 'pin':
        db.execute('INSERT OR REPLACE INTO forced_exit VALUES (?,?,?)', (node, caller, when))
    db.execute("""
        INSERT INTO pin_log(node,caller,caller_unit,time,kind,role,action,scope,updated_modules)
        VALUES (?,?,?,?,?,?,?,?,?)
    """, (node, caller, parent['id'], when, kind, role, action, label, updated))
    return dict(name=proof.label(node), caller=caller, caller_unit=parent['id'], time=when,
                kind=kind, role=role, action=action, scope=label, updated_modules=updated)


def check_door(proof, db, parent, node, name, plan, pins):
    root = proof.resolve(parent['theorems'][0])
    if node == root:
        raise ValueError(f'{name} is the current unit theorem')
    kind, = proof.query('SELECT kind FROM decl WHERE id=?', node).fetchone()
    if kind not in THEOREMS:
        raise ValueError(f'{name} is not a theorem')
    if node not in reachable(proof, [root], {node}):
        raise ValueError(f'{name} is outside the dependency closure of {parent["theorems"][0]}')
    if proof.owner(node) is None:
        raise ValueError(f'{name} has no proof-map module')
    if (db.execute('SELECT 1 FROM unit_names WHERE name=?', (name,)).fetchone()
            or db.execute("""
                SELECT 1 FROM units u JOIN edges e ON e.target=u.id AND e.source=u.parent
                WHERE u.status='draft' AND u.record->>'$.theorems[0]'=?
            """, (name,)).fetchone()
            or any(item['name'] == name for key in ('children', 'existing') for item in plan.get(key, ()))):
        raise ValueError(f'{name} is a unit theorem')
    destinations = {row['destination'] for row in plan.get('rows', ()) if row['name'] == name}
    if 'shell' in destinations or db.execute(
            "SELECT 1 FROM nav_folds WHERE name=? AND destination='shell'", (name,)).fetchone():
        raise ValueError(f'{name} is a registered shell')
    if 'bookkeeping' in destinations or any(
            item['name'] == name and item['library'] == 'bookkeeping' for item in plan.get('library', ())):
        raise ValueError(f'{name} is bookkeeping in this unit’s plan')
    if node in pins:
        raise ValueError(f'{name} is already a forced exit')


def trial_door(proof, node, pins, *, apply=False):
    db = proof.db
    db.execute('SAVEPOINT trial_door')
    keep = False
    try:
        scope, updated = pin_one(proof, node, pins | {node})
        lines, exits = proof.query('SELECT lines,exits FROM unit WHERE id=?', proof.owner(node)).fetchone()
        if node not in json.loads(exits):
            raise RuntimeError(f'{proof.label(node)} is missing from the trial module exits')
        keep = apply and lines >= DOOR_MIN_LINES
        return lines, scope, updated
    finally:
        if not keep:
            db.execute('ROLLBACK TO trial_door')
        db.execute('RELEASE trial_door')


def size_rejection(lines):
    if lines < DOOR_MIN_LINES:
        return f'Pinning yields a module of {lines} source lines. A door requires at least {DOOR_MIN_LINES}.'
    return None


def propose_door(name, role, unit, request, plan):
    if role not in NAV_PRESENTATION_ROLES:
        raise ValueError('Door proposals require splitter, plan_review or editor')
    store = Store()
    with store.connect() as db:
        previous = db.execute(f'SELECT {PROPOSAL_FIELDS} FROM door_proposals WHERE unit=? AND request=?',
                              (unit, request)).fetchone()
        if previous is not None:
            return dict(zip(PROPOSAL_FIELDS.split(','), previous))
        parent = store.unit(unit, db)
        if parent['status'] != 'active':
            raise ValueError('Door proposals require an active unit')
        lines = None
        index = (INDEX / 'index.sqlite').as_uri() + '?mode=rw'
        # Store's write lock serializes this trial with close and unpin. A
        # separate map transaction lets us roll back even the map's journal changes.
        with closing(sqlite3.connect(index, uri=True, timeout=60)) as map_db, local_map(map_db, 'main') as proof:
            map_db.execute('BEGIN')
            try:
                node = proof.resolve(name)
                name = proof.label(node)
                pins = {node for node, in proof.query('SELECT id FROM forced_exit')}
                check_door(proof, db, parent, node, name, plan, pins)
                lines, _, _ = trial_door(proof, node, pins)
                reason = size_rejection(lines)
            except ValueError as error:
                reason = str(error)
        row = db.execute(f"""
            INSERT INTO door_proposals(name,role,unit,request,time,status,reason,lines)
            VALUES (?,?,?,?,?,?,?,?) RETURNING {PROPOSAL_FIELDS}
        """, (name, role, unit, request, datetime.now(timezone.utc).isoformat(),
              'rejected' if reason else 'pending', reason, lines)).fetchone()
        return dict(zip(PROPOSAL_FIELDS.split(','), row))


def apply_doors(proof, parent, pins, plan):
    db = proof.db
    proposals = db.execute("""
        SELECT id,name,role FROM door_proposals WHERE unit=? AND status='pending' ORDER BY id
    """, (parent['id'],)).fetchall()
    for proposal, name, role in proposals:
        lines = None
        try:
            node = proof.resolve(name)
            check_door(proof, db, parent, node, name, plan, pins)
            lines, scope, updated = trial_door(proof, node, pins, apply=True)
            reason = size_rejection(lines)
        except ValueError as error:
            reason = str(error)
        status = 'rejected' if reason else 'applied'
        db.execute('UPDATE door_proposals SET status=?,reason=?,lines=? WHERE id=?',
                   (status, reason, lines, proposal))
        if not reason:
            pins.add(node)
            yield log_pin(proof, node, parent, 'door', scope, updated, role=role)


def close_parent(parent_id, status, prepare=None, *, door_plan=None, grade=None):
    """`grade` is the importance the closing plan was split under (default: the current one); a
    unit recalibrated to level 2 after its split keeps its plan."""
    if status not in ('skeleton', 'passed', 'lean_open'):
        raise ValueError('Invalid unit close status')
    store = Store()
    with store.connect() as db:
        parent = store.unit(parent_id, db)
        if parent['status'] == 'withdrawn':
            raise unit_store.UnitWithdrawn(parent_id)
        if prepare and parent['status'] == 'active':
            prepare(store, db)
            parent = store.unit(parent_id, db)
        if parent['status'] not in ('active', status) and (parent['status'], status) != ('lean_open', 'passed'):
            raise ValueError(f'Cannot close a unit with status {parent["status"]}')
        uses = [store.unit(id, db) for id in parent['used_units']]
        children = [unit for unit in uses if unit['parent'] == parent_id and unit['status'] == 'draft']
        events = []
        with writable_map(db) as proof:
            pinned = {node for node, in db.execute('SELECT id FROM forced_exit')}
            root = proof.resolve(parent['theorems'][0])
            targets = {proof.resolve(unit['theorems'][0]) for unit in uses}
            if targets - (reachable(proof, [root], targets) - {root}):
                raise ValueError('At least one used theorem is outside the parent dependency closure')
            # A unit graded 2 that turns out to contain unit-worthy results is allowed children
            # (user 2026-11-25: leafness comes from the split, not from the grade).
            for child in children:
                name, = child['theorems']
                node = proof.resolve(name)
                if name != proof.label(node):
                    raise ValueError(f'Use the canonical Lean name {proof.label(node)}')
                kind, = proof.query('SELECT kind FROM decl WHERE id=?', node).fetchone()
                if kind not in THEOREMS or proof.owner(node) is None:
                    raise ValueError(f'{name} is not a theorem in the map')
                winner = db.execute('SELECT unit FROM unit_names WHERE name=?', (name,)).fetchone()
                if winner:
                    use, = winner
                    # Withdraw the draft from this parent's uses while keeping its provenance.
                    db.execute('DELETE FROM edges WHERE source=? AND target=?', (parent_id, child['id']))
                    if not db.execute('SELECT 1 FROM edges WHERE source=? AND target=?',
                                      (parent_id, use)).fetchone():
                        store._edge(db, parent_id, use, child['parent_role'])
                    continue
                db.execute('INSERT INTO unit_names VALUES (?,?)', (name, child['id']))
                if node not in pinned:
                    pinned.add(node)
                    scope, updated = pin_one(proof, node, pinned)
                    events.append(log_pin(proof, node, parent, 'unit', scope, updated))
                elif node in proof.door_exits:
                    events.append(log_pin(proof, node, parent, 'unit', None, 0))
                exits, = proof.query('SELECT exits FROM unit WHERE id=?', proof.owner(node)).fetchone()
                if node not in json.loads(exits):
                    raise ValueError(f'{name} is missing from its module exits')
                record, = db.execute('SELECT record FROM units WHERE id=?', (child['id'],)).fetchone()
                record = json.loads(record) | dict(module=name)
                child_status = 'claimed_known' if record.get('known_claim') else 'active'
                db.execute('UPDATE units SET status=?,record=? WHERE id=?',
                           (child_status, json.dumps(record), child['id']))
                if owner := store.known_fold(name, db):
                    # A unit established later also protects its entire branch.
                    run_root = proof.resolve(store.unit('U0', db)['theorems'][0])
                    nodes = dominated_declarations(
                        proof, run_root, node, unit_store.DB.parent / 'dependency-statistics')
                    db.executemany('DELETE FROM known_folds WHERE name=? AND unit=?',
                                   ((member, owner) for member in declaration_names(proof, nodes)))
                    logging.warning('%s sits inside known result %s. Its dominator branch has been kept visible.',
                                    name, store.unit(owner, db)['theorems'][0])
            if parent['status'] == 'active':
                if door_plan is None:
                    door_plan = parent | {'rows': parent['coverage'] or parent['rows']}
                events.extend(apply_doors(proof, parent, pinned, door_plan))
            db.execute('UPDATE units SET status=? WHERE id=?', (status, parent_id))
    return events


def unpin_door(name):
    store = Store()
    with store.connect() as db, writable_map(db) as proof:
        node = proof.resolve(name)
        if node not in proof.door_exits:
            raise ValueError(f'{proof.label(node)} is not an active door')
        unit, role = proof.door_exits[node]
        parent = store.unit(unit, db)
        db.execute('DELETE FROM forced_exit WHERE id=?', (node,))
        pinned = {node for node, in db.execute('SELECT id FROM forced_exit')}
        scope, updated = pin_one(proof, node, pinned, unpin=True)
        return log_pin(proof, node, parent, 'door', scope, updated, role=role, action='unpin')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('unit_or_command', metavar='UNIT|unpin_door')
    parser.add_argument('status_or_theorem', metavar='STATUS|THEOREM')
    parser.add_argument('--run', help='Run containing the door to remove')
    args = parser.parse_args()
    try:
        if args.unit_or_command == 'unpin_door':
            from pipeline import remove_door

            if not args.run:
                parser.error('unpin_door requires --run RUN')
            result = remove_door(args.run, args.status_or_theorem)
        else:
            if args.run or args.status_or_theorem not in ('passed', 'lean_open'):
                parser.error('Specify a unit and status (passed or lean_open)')
            result = close_parent(args.unit_or_command, args.status_or_theorem)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.exit(1, f'{error}\n')
