"""Apply restructure-audit plans to a live run.

Phase 1 applies `cite_known` and `dedupe`. Phase 2 applies `group`, `merge` and `flatten`.
`restate` is never applied; it is only listed. Every applied action is journaled with the
complete previous rows of the units it touches, so `--revert` restores them exactly.

All writes follow the V2-M/V2-O protocol: the dispatch lock (with the run-lock check of the
claim sweep), one short BEGIN IMMEDIATE transaction per action, and a recheck of every unit's
checkpoint inside the lock. A unit that is being worked on is never touched; its action is
deferred and can be applied by running the same phase again later.
"""
import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import re
import sqlite3

from claim_sweep import descendants, sweep_dispatch, unstarted_descendants, unstarted_state
from pipeline import QUEUE_STATUSES, SAFE_ID, configure, initial_state, read, save
from rebuild import BASE
from store import SECTION, Store
from watch import append, records, stamp

PHASES = {1: ('cite_known', 'dedupe'), 2: ('group', 'merge', 'flatten')}
KNOWN = {'claimed_known', 'known_confirmed', 'known'}
PARKED = KNOWN | {'deduped', 'withdrawn', 'merged'}
CODEX_LIMIT = '2026-11-25T12:11:00+00:00'
NEW = re.compile(r'NEW-\d+')
SOURCE_FATES = {'merged', 'flattened'}
JOURNAL = 'restructure_journal.jsonl'
LOG = 'restructure.jsonl'


def locate_run(name):
    """The run directory; `runs` may be a symlink to the live workspace."""
    if not SAFE_ID.fullmatch(name):
        raise ValueError('Invalid run identifier')
    run = (BASE / 'runs' / name).resolve()
    if not all((run / entry).is_file() for entry in ('manifest.json', 'store.sqlite')):
        raise ValueError(f'Unknown run {name}')
    return run


def depth(uid):
    return uid.count('.')


def ancestor_or_self(a, b):
    return b == a or b.startswith(a + '.')


def load_plans(directory):
    plans = {}
    for path in sorted(Path(directory).glob('*.raw.json')):
        target = path.name.removesuffix('.raw.json')
        cli, _ = json.JSONDecoder().raw_decode(path.read_text())
        match = re.search(r'\{.*\}', cli['result'], re.S)
        if not match:
            raise ValueError(f'No JSON plan in {path.name}')
        plans[target] = json.loads(match.group(0))
    return plans


# ---------------------------------------------------------------- interpretation

def creating_parent(uid):
    return uid.rpartition('.')[0] or None


def merge_pairs(target, op, plan):
    """Return [(source, destination)] for a merge or flatten operation.

    A destination is an existing unit id or ('section', audit, NEW-k).
    """
    units = list(op['units'])
    fates = {row['unit']: row['fate'] for row in plan.get('mapping', ())}
    if op['op'] == 'flatten':
        if len(units) == 2:
            a, b = units
            if creating_parent(b) == a:
                return [(b, a)]
            if creating_parent(a) == b:
                return [(a, b)]
            return []
        return [(units[0], creating_parent(units[0]))]
    if NEW.fullmatch(units[-1]):
        return [(x, ('section', target, units[-1])) for x in units[:-1]]
    sources = [x for x in units if fates.get(x) in SOURCE_FATES]
    if not sources:
        siblings = len(units) > 1 and len({creating_parent(x) for x in units}) == 1
        if len(units) > 1 and not siblings:
            sources = units[:-1]  # [X..., P]: fold the others into the last unit.
        else:
            return [(x, creating_parent(x)) for x in units]  # Fold into the shared parent's own layer.
    others = [x for x in units if x not in sources]
    if len(others) == 1:
        return [(x, others[0]) for x in sources]
    containers = {x: c['id'] for c in plan.get('new_children', ()) for x in c['contains'] if x != c['id']}
    result = []
    for x in sources:
        parent = creating_parent(x)
        dest = containers.get(x)
        if dest and NEW.fullmatch(dest) and dest in op.get('reason', ''):
            result.append((x, ('section', target, dest)))  # "These fold into NEW-k's own layer"
        elif (dest and not NEW.fullmatch(dest) and dest not in sources
              and (dest == parent or creating_parent(dest) == parent)):
            result.append((x, dest))  # The new child that contains it: its parent or a sibling.
        else:
            result.append((x, parent))
    return result


def group_spec(target, index, op, plan):
    members = list(op['units'])
    key = None
    for child in plan.get('new_children', ()):
        if NEW.fullmatch(child['id']) and set(members) <= set(child['contains']):
            key, statement = child['id'], child['statement']
            break
    parents = {creating_parent(m) for m in members}
    parent = parents.pop() if len(parents) == 1 else target
    if key is None:
        key, statement = f'G{index}', op.get('new_statement', '')
    return dict(parent=parent, key=key, members=members,
                statement=op.get('new_statement') or statement, reason=op.get('reason', ''))


def interpret(plans):
    """Expand every plan operation into per-unit actions with a comparable descriptor."""
    actions, restates, notes = [], [], []
    for target, plan in plans.items():
        for index, op in enumerate(plan['operations'], 1):
            op_id = f'{target}#{index}'
            base = dict(op_id=op_id, audit=target, op=op['op'], reason=op.get('reason', ''),
                        new_statement=op.get('new_statement', ''))
            kind = op['op']
            if kind == 'restate':
                restates.extend(base | dict(unit=u) for u in op['units'])
            elif kind == 'keep':
                actions.extend(base | dict(id=f'{op_id}:{u}', unit=u, descriptor=('keep',)) for u in op['units'])
            elif kind == 'cite_known':
                for u in op['units']:
                    if NEW.fullmatch(u):
                        notes.append(base | dict(unit=u, note='cites a new group node, which has no Lean entry '
                                                 'to verify; not applicable'))
                        continue
                    actions.append(base | dict(id=f'{op_id}:{u}', unit=u, descriptor=('cite',)))
            elif kind == 'dedupe':
                *sources, duplicate = op['units']
                for u in sources:
                    actions.append(base | dict(id=f'{op_id}:{u}', unit=u, duplicate_of=duplicate,
                                               descriptor=('dedupe', duplicate)))
            elif kind in ('merge', 'flatten'):
                pairs = merge_pairs(target, op, plan)
                if not pairs:
                    notes.append(base | dict(unit=','.join(op['units']), note='could not interpret'))
                for source, dest in pairs:
                    actions.append(base | dict(id=f'{op_id}:{source}', unit=source, dest=dest,
                                               descriptor=('merge', dest if isinstance(dest, str) else tuple(dest))))
            elif kind == 'group':
                spec = group_spec(target, index, op, plan)
                members = frozenset(spec['members'])
                action = base | dict(id=op_id, unit=None, group=spec)
                actions.append(action)
                for member in spec['members']:
                    actions.append(base | dict(id=f'{op_id}:{member}', unit=member, member_of=op_id,
                                               descriptor=('group', spec['parent'], members)))
    return actions, restates, notes


def resolve(plans):
    """Apply the closer-audit rule. Returns (winning actions, conflicts, duplicates, restates, notes)."""
    actions, restates, notes = interpret(plans)
    opinions = {}
    for action in actions:
        if action['unit']:
            opinions.setdefault((action['audit'], action['unit']), set()).add(action['descriptor'])
    fates = {(target, row['unit']): row['fate'] for target, plan in plans.items() for row in plan.get('mapping', ())}

    def opinion(audit, unit):
        if (audit, unit) in opinions:
            return opinions[audit, unit]
        if (audit, unit) in fates:
            return {('fate', fates[audit, unit])}
        if audit == unit:
            return {('self',)}
        return None

    def agrees(descriptor, view):
        if descriptor in view:
            return True
        for item in view:
            if item[0] != 'fate':
                continue
            fate = item[1]
            if (fate == 'cited' and descriptor[0] == 'cite' or fate == 'deduped' and descriptor[0] == 'dedupe'
                    or fate in SOURCE_FATES and descriptor[0] == 'merge'
                    or fate == 'reparented' and descriptor[0] == 'group'):
                return True
        return False

    winners, conflicts, duplicates = [], [], []
    dropped_groups = set()
    for action in actions:
        unit, audit = action['unit'], action['audit']
        if unit is None:
            winners.append(action)  # A group container; dropped below if a member loses.
            continue
        if action['descriptor'][0] == 'keep':
            continue
        whole = action['descriptor'][0] in ('cite', 'dedupe')
        own_distance = depth(unit) - depth(audit) if ancestor_or_self(audit, unit) else None
        closer = sorted((other for other in plans if other != audit and ancestor_or_self(other, unit)
                         and (whole or other != unit)
                         and (own_distance is None or depth(other) > depth(audit))), key=depth, reverse=True)
        decided = None
        for other in closer:
            view = opinion(other, unit)
            if view is None:
                continue
            decided = (other, view)
            break
        if decided is None:
            winners.append(action)
            continue
        other, view = decided
        row = dict(unit=unit, op_id=action['op_id'], op=action['op'], audit=audit, winner=other,
                   winner_view=sorted(str(v) for v in view))
        if agrees(action['descriptor'], view):
            duplicates.append(row)
        else:
            conflicts.append(row)
        if action.get('member_of'):
            dropped_groups.add(action['member_of'])
    # A group is applied as a whole: drop it if any of its members lost to a closer audit.
    kept = []
    for action in winners:
        group = action.get('member_of') or (action['id'] if 'group' in action else None)
        if group in dropped_groups:
            continue
        kept.append(action)
    # Identical per-unit actions proposed by several audits are applied once.
    seen, unique = set(), []
    for action in kept:
        signature = (action['unit'], action.get('descriptor'), action.get('id') if 'group' in action else None)
        if action['unit'] and signature in seen:
            continue
        seen.add(signature)
        unique.append(action)
    return unique, conflicts, duplicates, restates, notes


# ---------------------------------------------------------------- live state

class Context:
    def __init__(self, run):
        self.run = run
        self.repo = Store()

    def state(self, uid):
        path = self.run / 'units' / uid / 'state.json'
        return read(path) if path.exists() else None

    def not_started(self, uid, status):
        return status == 'active' and unstarted_state(self.run, uid, {'arrive'}) is not None

    def live(self, uid, status):
        """Being worked on: a queued unit whose checkpoint has started and is not done or paused."""
        if status not in QUEUE_STATUSES:
            return False
        state = self.state(uid)
        if state is None or state['stage'] in ('done', 'paused'):
            return False
        return not self.not_started(uid, status)


@contextmanager
def write_lock(ctx):
    with sweep_dispatch(ctx.run), ctx.repo.connect() as db:
        yield db


class Change:
    """Collect the previous rows of everything an action touches."""

    def __init__(self, ctx, db, action, dry_run=False):
        self.ctx, self.db, self.action, self.dry_run = ctx, db, action, dry_run
        self.before, self.created, self.states, self.folds = {}, [], {}, {}

    def row(self, uid):
        found = self.db.execute('SELECT parent,status,record FROM units WHERE id=?', (uid,)).fetchone()
        return list(found) if found else None

    def touch(self, uid):
        if uid not in self.before:
            self.before[uid] = self.row(uid)

    def update(self, uid, *, parent=None, status=None, record=None):
        self.touch(uid)
        current = self.row(uid)
        self.db.execute('UPDATE units SET parent=?,status=?,record=? WHERE id=?',
                        (current[0] if parent is None else parent, status or current[1],
                         current[2] if record is None else json.dumps(record), uid))

    def drop_provisional_folds(self, uid):
        rows = self.db.execute('SELECT name,destination FROM provisional_folds WHERE unit=?', (uid,)).fetchall()
        if rows:
            self.folds.setdefault(uid, [list(row) for row in rows])
            self.db.execute('DELETE FROM provisional_folds WHERE unit=?', (uid,))

    def record(self, uid):
        return json.loads(self.row(uid)[2])

    def create_section(self, parent, record):
        number = 1
        while self.db.execute('SELECT 1 FROM units WHERE id=?', (f'{parent}.s{number}',)).fetchone():
            number += 1
        uid = f'{parent}.s{number}'
        self.db.execute('INSERT INTO units VALUES (?,?,?,?)', (uid, parent, 'skeleton', json.dumps(record)))
        self.before[uid] = None
        self.created.append(uid)
        return uid

    def save_state(self, uid, state):
        path = self.ctx.run / 'units' / uid / 'state.json'
        key = str(path)
        if key not in self.states:
            self.states[key] = path.read_text() if path.exists() else None
        if self.dry_run:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        save(path, state)

    def edges(self):
        units = list(self.before)
        marks = ','.join('?' for _ in units)
        return [list(row) for row in self.db.execute(
            f'SELECT source,target,role FROM edges WHERE source IN ({marks}) OR target IN ({marks}) ORDER BY rowid',
            units + units)]

    def entry(self, phase, summary):
        return dict(time=stamp(), action=self.action['id'], op_id=self.action.get('op_id', self.action['id']),
                    op=self.action.get('op'), audit=self.action.get('audit'), phase=phase, summary=summary,
                    before=self.before, after={uid: self.row(uid) for uid in self.before},
                    edges=self.edges(), states=self.states, created=self.created, provisional_folds=self.folds)


def audit_meta(action, **extra):
    return dict(source='restructure_audit', op_id=action['op_id'], audit=action['audit'], op=action['op'],
                reason=action['reason'], applied=stamp()) | extra


def withdraw_unstarted(ctx, change, uid):
    branch = descendants(change.db, uid)
    withdrawn = list(unstarted_descendants(ctx.run, branch))
    for child in withdrawn:
        record = change.record(child)
        change.update(child, status='withdrawn', record=record | dict(withdrawn_by=uid))
        del branch[child]
    kept = {child: status for child, status in branch.items() if status not in ('withdrawn',)}
    return withdrawn, kept


def citation(reason):
    match = re.search(r'Sources?:\s*(.+)$', reason, re.S)
    text = ' '.join((match.group(1) if match else reason).split())
    book = re.search(r'Introduction to|Cyclotomic Fields|Base Change for GL|Math(?:ematics|\.)? Studies|'
                     r'Lecture Notes|\bbook\b', text, re.I)
    return dict(kind='book' if book else 'paper', citation=text,
                theorem_ref='As identified in the restructure audit: ' + ' '.join(reason.split()),
                source='restructure_audit')


# ---------------------------------------------------------------- phase 1

def apply_cite(ctx, change, action):
    uid = action['unit']
    row = change.row(uid)
    if row is None:
        return 'skipped', 'not in the store'
    parent, status, _ = row
    record = change.record(uid)
    if record.get('kind') == SECTION:
        return 'skipped', 'section node'
    if status in KNOWN:
        return 'skipped', f'already {status}'
    if status in ('withdrawn', 'deduped', 'merged'):
        return 'skipped', f'already {status}' + (f' by {record.get("withdrawn_by")}' if record.get('withdrawn_by') else '')
    if ctx.live(uid, status):
        return 'deferred', f'{uid} is being worked on (stage {ctx.state(uid)["stage"]})'
    claim = citation(action['reason'])
    meta = audit_meta(action, restore_status=status)
    if status == 'skeleton':
        withdrawn, kept = withdraw_unstarted(ctx, change, uid)
        change.update(uid, status='claimed_known', record=record | dict(
            known_claim=claim, known_claim_reason=action['reason'], branch_claim=True, restructure=meta))
        return 'applied', dict(mode='branch', withdrawn=withdrawn, kept_descendants=kept)
    if status == 'active' and not change.db.execute('SELECT 1 FROM edges WHERE source=?', (uid,)).fetchone():
        # A waiting or paused unit has no branch: park it exactly like a queue claim (V2-M).
        state = ctx.state(uid) or initial_state()
        change.save_state(uid, state | dict(known_claim=claim, known_claim_reason=action['reason']))
        change.drop_provisional_folds(uid)
        change.update(uid, status='claimed_known', record=record | dict(
            known_claim=claim, known_claim_reason=action['reason'], suspected_known=False, restructure=meta))
        return 'applied', dict(mode='queue', withdrawn=[], kept_descendants={})
    return 'skipped', f'status {status} cannot be cited'


def apply_dedupe(ctx, change, action):
    uid, duplicate = action['unit'], action['duplicate_of']
    row, other = change.row(uid), change.row(duplicate)
    if row is None or other is None:
        return 'skipped', 'unit or duplicate not in the store'
    if ancestor_or_self(uid, duplicate) or ancestor_or_self(duplicate, uid):
        return 'skipped', 'a unit cannot duplicate its own ancestor or descendant'
    _, status, _ = row
    record = change.record(uid)
    if status in KNOWN:
        return 'skipped', f'already {status} (covered by its citation)'
    if status in ('withdrawn', 'deduped', 'merged'):
        return 'skipped', f'already {status}'
    if ctx.live(uid, status):
        return 'deferred', f'{uid} is being worked on (stage {ctx.state(uid)["stage"]})'
    if status not in ('active', 'skeleton'):
        return 'skipped', f'status {status} cannot be deduped'
    withdrawn, kept = withdraw_unstarted(ctx, change, uid) if status == 'skeleton' else ([], {})
    change.drop_provisional_folds(uid)
    change.update(uid, status='deduped', record=record | dict(
        duplicate_of=duplicate, restructure=audit_meta(action, restore_status=status)))
    target_status = other[1]
    return 'applied', dict(duplicate_status=target_status, withdrawn=withdrawn, kept_descendants=kept)


# ---------------------------------------------------------------- phase 2

def parked_ancestor(change, uid):
    parent = change.row(uid)[0] if change.row(uid) else None
    while parent:
        _, status, record = change.row(parent)
        if status in KNOWN | {'deduped'}:
            return parent, status
        parent = change.row(parent)[0]
    return None


def find_section(db, audit, key):
    row = db.execute("""SELECT id FROM units WHERE record->>'kind'='section'
                        AND record->>'$.restructure.audit'=? AND record->>'$.restructure.key'=?""",
                     (audit, key)).fetchone()
    return row[0] if row else None


def real_destination(change, dest):
    """Follow merges and sections to (unit owning the layer, node receiving the children)."""
    seen = set()
    node = dest
    while True:
        if node in seen:
            raise ValueError(f'merge cycle at {node}')
        seen.add(node)
        row = change.row(node)
        if row is None:
            return None, None
        record = json.loads(row[2])
        if row[1] == 'merged':
            meta = record.get('restructure') or {}
            node = meta.get('children_to') or record['merged_into']
            continue
        if record.get('kind') == SECTION:
            owner = change.ctx.repo.real_parent(node, change.db)
            return owner, node
        return node, node


def apply_merge(ctx, change, action, phase_actions):
    uid, dest = action['unit'], action['dest']
    row = change.row(uid)
    if row is None:
        return 'skipped', 'not in the store'
    if isinstance(dest, (list, tuple)):
        section = find_section(change.db, dest[1], dest[2])
        if section is None:
            return 'waiting', f'section {dest[1]}/{dest[2]} does not exist yet'
        dest_node = section
    else:
        dest_node = dest
    owner, children_to = real_destination(change, dest_node)
    if owner is None:
        return 'skipped', f'destination {dest_node} not in the store'
    if ancestor_or_self(uid, owner) and uid != owner:
        return 'skipped', 'cannot merge a unit into its own descendant'
    if uid == owner:
        return 'skipped', 'already merged into the destination'
    owner_status = change.row(owner)[1]
    if owner_status in PARKED:
        return 'skipped', f'destination {owner} is {owner_status}'
    parent, status, _ = row
    record = change.record(uid)
    if hit := parked_ancestor(change, uid):
        return 'skipped', f'inside parked branch {hit[0]} ({hit[1]})'
    if status in KNOWN:
        return 'skipped', f'{status}: kept as a cited input rather than merged'
    if status in ('withdrawn', 'deduped', 'merged'):
        return 'skipped', f'already {status}'
    children = [child for child, in change.db.execute('SELECT id FROM units WHERE parent=? ORDER BY id', (uid,))]
    involved = [uid] + ([owner] if children else []) + children
    for other in involved:
        other_status = change.row(other)[1]
        if ctx.live(other, other_status):
            return 'deferred', f'{other} is being worked on (stage {ctx.state(other)["stage"]})'
    meta = audit_meta(action, merged_into=owner, children_to=children_to, restore_status=status)
    if ctx.not_started(uid, status) and not children:
        change.drop_provisional_folds(uid)
        change.update(uid, status='withdrawn', record=record | dict(
            withdrawn_by=owner, merged_into=owner, restructure=meta))
        return 'applied', dict(mode='withdrawn', merged_into=owner)
    if status not in ('skeleton', 'passed', 'lean_open', 'active'):
        return 'skipped', f'status {status} cannot be merged'
    for child in children:
        change.update(child, parent=children_to)
    change.update(uid, status='merged', record=record | dict(merged_into=owner, restructure=meta))
    return 'applied', dict(mode='merged', merged_into=owner, children_to=children_to, reparented=children)


def apply_group(ctx, change, action, phase_actions):
    spec = action['group']
    parent = spec['parent']
    if change.row(parent) is None:
        return 'skipped', f'parent {parent} not in the store'
    if hit := parked_ancestor(change, spec['members'][0]):
        return 'skipped', f'inside parked branch {hit[0]} ({hit[1]})'
    if change.row(parent)[1] in KNOWN | {'deduped', 'withdrawn', 'merged'}:
        return 'skipped', f'parent {parent} is {change.row(parent)[1]}'
    if find_section(change.db, action['audit'], spec['key']):
        return 'skipped', 'section already exists'
    incoming = {a['unit'] for a in phase_actions if a.get('dest') == ('section', action['audit'], spec['key'])}
    moving, waiting = [], []
    for member in spec['members']:
        row = change.row(member)
        if row is None:
            return 'skipped', f'member {member} not in the store'
        member_parent, status, record = row
        if status == 'merged' or (status == 'withdrawn' and json.loads(record).get('merged_into')):
            continue  # Its layer already lives in its merge destination.
        if member_parent == parent:
            moving.append(member)
        elif creating_parent(member) in incoming:
            continue  # Arrives with its parent's merge into this section.
        else:
            waiting.append(f'{member} is under {member_parent}')
    if waiting:
        return 'waiting', '; '.join(waiting)
    if not moving:
        return 'skipped', 'no member remains to group'
    for member in [parent, *moving]:
        if ctx.live(member, change.row(member)[1]):
            return 'deferred', f'{member} is being worked on (stage {ctx.state(member)["stage"]})'
    section = change.create_section(parent, dict(
        kind=SECTION, theorems=[], statement=spec['statement'], importance=None,
        restructure=audit_meta(action, key=spec['key'], members=spec['members'])))
    for member in moving:
        change.update(member, parent=section)
    return 'applied', dict(section=section, parent=parent, reparented=moving)


# ---------------------------------------------------------------- driver

def applied_actions(run):
    active = {}
    for row in records(run / JOURNAL):
        if 'revert' in row:
            active.pop(row['revert'], None)
        else:
            active[row['action']] = row
    return active


def execute_phase(run_name, plans_dir, phase, dry_run=False):
    run = locate_run(run_name)
    configure(run)
    ctx = Context(run)
    plans = load_plans(plans_dir)
    actions, conflicts, duplicates, restates, notes = resolve(plans)
    wanted = [a for a in actions if a['op'] in PHASES[phase] and ('group' in a or a['op'] != 'group')]
    done = applied_actions(run)
    results = []
    pending = [a for a in wanted if a['id'] not in done]
    for action in wanted:
        if action['id'] in done:
            results.append(dict(action=action, outcome='already_applied', detail=done[action['id']]['summary']))
    # Actions can wait on each other (a section, or a member reaching its parent): iterate to a fixpoint.
    progress = True
    while pending and progress:
        progress = False
        remaining = []
        for action in pending:
            outcome, detail = run_action(ctx, action, wanted, phase, dry_run)
            if outcome == 'waiting':
                remaining.append((action, detail))
                continue
            progress = progress or outcome in ('applied', 'would_apply')
            results.append(dict(action=action, outcome=outcome, detail=detail))
        pending = [a for a, _ in remaining]
        if not progress or dry_run:
            outcome = 'waiting' if dry_run else 'deferred'
            results.extend(dict(action=a, outcome=outcome, detail=f'waits: {d}') for a, d in remaining)
            break
    for row in results:
        append(run / LOG, dict(time=stamp(), phase=phase, dry_run=dry_run, action=row['action']['id'],
                               op=row['action']['op'], outcome=row['outcome'], detail=row['detail']))
    return dict(results=results, conflicts=conflicts, duplicates=duplicates, restates=restates, notes=notes)


def run_action(ctx, action, phase_actions, phase, dry_run):
    try:
        with write_lock(ctx) as db:
            change = Change(ctx, db, action, dry_run)
            if action['op'] == 'cite_known':
                outcome, detail = apply_cite(ctx, change, action)
            elif action['op'] == 'dedupe':
                outcome, detail = apply_dedupe(ctx, change, action)
            elif action['op'] == 'group':
                outcome, detail = apply_group(ctx, change, action, phase_actions)
            else:
                outcome, detail = apply_merge(ctx, change, action, phase_actions)
            if outcome != 'applied':
                db.rollback()
                return outcome, detail
            if dry_run:
                db.rollback()
                return 'would_apply', detail
            append(ctx.run / JOURNAL, change.entry(phase, detail))
        return 'applied', detail
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as error:
        return 'error', str(error).partition('\n')[0] or type(error).__name__


def revert(run_name, target=None):
    """Undo journaled actions, newest first. `target` is an action id, an op id, or None for all."""
    run = locate_run(run_name)
    configure(run)
    ctx = Context(run)
    active = applied_actions(run)
    chosen = [row for key, row in active.items()
              if target is None or key == target or row['op_id'] == target]
    if not chosen:
        raise ValueError(f'No applied restructure action matches {target}')
    chosen.sort(key=lambda row: row['time'], reverse=True)
    reverted = []
    for row in chosen:
        drift = []
        with write_lock(ctx) as db:
            for uid, before in row['before'].items():
                current = db.execute('SELECT parent,status,record FROM units WHERE id=?', (uid,)).fetchone()
                after = row['after'].get(uid)
                if current is not None and after is not None and list(current) != after:
                    drift.append(uid)
            for uid, before in row['before'].items():
                if before is None:
                    continue
                current = db.execute('SELECT parent,status,record FROM units WHERE id=?', (uid,)).fetchone()
                after = row['after'].get(uid)
                if before[1:] == after[1:] and current is not None and list(current)[1:] != after[1:]:
                    # Only its parent changed here; keep the progress made since.
                    db.execute('UPDATE units SET parent=? WHERE id=?', (before[0], uid))
                    continue
                db.execute('UPDATE units SET parent=?,status=?,record=? WHERE id=?', (*before, uid))
                if before[1] != 'known_confirmed':
                    db.execute('DELETE FROM known_folds WHERE unit=?', (uid,))
            for uid in reversed(row['created']):
                if db.execute('SELECT 1 FROM units WHERE parent=?', (uid,)).fetchone():
                    raise ValueError(f'{uid} still has children; revert the later action that moved them first')
                db.execute('DELETE FROM units WHERE id=?', (uid,))
            current_edges = {tuple(edge) for edge in db.execute(
                f"SELECT source,target,role FROM edges WHERE source IN ({','.join('?' * len(row['before']))}) "
                f"OR target IN ({','.join('?' * len(row['before']))})", [*row['before'], *row['before']])}
            if current_edges != {tuple(edge) for edge in row['edges']}:
                drift.append('edges')
            for uid, folds in row.get('provisional_folds', {}).items():
                db.executemany('INSERT OR IGNORE INTO provisional_folds VALUES (?,?,?)',
                               ((uid, name, destination) for name, destination in folds))
            for key, content in row['states'].items():
                path = Path(key)
                if content is None:
                    path.unlink(missing_ok=True)
                else:
                    save(path, json.loads(content))
            append(run / JOURNAL, dict(time=stamp(), revert=row['action'], drift=drift))
        reverted.append((row['action'], drift))
    return reverted


# ---------------------------------------------------------------- verifier cleanup

def bogus(entry, since, until):
    time = entry.get('time') or ''
    return (entry.get('verdict') == 'unverifiable' and entry.get('web_search_events') == []
            and time >= since and (until is None or time < until))


def clean_verdicts(run_name, since=CODEX_LIMIT, until=None, dry_run=False):
    """Remove verifier attempts that the quota failure produced, so they do not count as attempts."""
    run = locate_run(run_name)
    configure(run)
    ctx = Context(run)
    removed = []
    with write_lock(ctx) as db:
        action = dict(id=f'verdict-cleanup@{stamp()}', op='verdict_cleanup', audit=None, op_id='verdict-cleanup')
        change = Change(ctx, db, action)
        for uid, record in db.execute("SELECT id,record FROM units WHERE json_array_length(record,"
                                      "'$.known_verification_history') > 0").fetchall():
            record = json.loads(record)
            history = record['known_verification_history']
            keep = [entry for entry in history if not bogus(entry, since, until)]
            if len(keep) == len(history):
                continue
            latest = record.get('known_verification')
            if latest is not None and bogus(latest, since, until):
                latest = keep[-1] if keep else None
            removed.extend(dict(unit=uid, time=entry['time'], evidence=entry.get('evidence', '')[:120])
                           for entry in history if bogus(entry, since, until))
            change.update(uid, record=record | dict(known_verification_history=keep, known_verification=latest))
        if not removed or dry_run:
            db.rollback()
        else:
            append(run / JOURNAL, change.entry(0, dict(removed=len(removed))))
    return removed


# ---------------------------------------------------------------- CLI

def describe(action):
    if action['op'] == 'group':
        spec = action['group']
        return f"group {spec['key']} under {spec['parent']}: {', '.join(spec['members'])}"
    if action['op'] in ('merge', 'flatten'):
        dest = action['dest'] if isinstance(action['dest'], str) else f"section {action['dest'][1]}/{action['dest'][2]}"
        return f"{action['op']} {action['unit']} into {dest}"
    if action['op'] == 'dedupe':
        return f"dedupe {action['unit']} → {action['duplicate_of']}"
    return f"{action['op']} {action['unit']}"


def report(outcome, phase, dry_run):
    lines = [f'# Restructure phase {phase}' + (' (dry run: nothing written)' if dry_run else '')]
    for row in outcome['results']:
        detail = row['detail']
        if isinstance(detail, dict):
            detail = json.dumps(detail, ensure_ascii=False)
        lines.append(f"{row['outcome']:16} {row['action']['id']:28} {describe(row['action'])} — {detail}")
    phase_ops = PHASES[phase]
    for title, rows in (('Conflicts (the closer audit wins)', outcome['conflicts']),
                        ('Duplicate proposals (same change from a farther audit, applied once)', outcome['duplicates'])):
        lines.append(f'## {title}')
        grouped = {}
        for row in rows:
            if row['op'] in phase_ops:
                grouped.setdefault((row['op_id'], row['op'], row['audit'], row['winner']), []).append(row)
        for (op_id, op, audit, winner), items in grouped.items():
            views = sorted({view for row in items for view in row['winner_view']})
            lines.append(f"{op_id} {op} {', '.join(row['unit'] for row in items)} (audit {audit}) → "
                         f"{'overridden by' if 'Conflicts' in title else 'same as'} audit {winner}: "
                         + '; '.join(view if len(view) < 90 else view[:87] + '...' for view in views))
    lines.append('## Not applicable')
    for row in outcome['notes']:
        if row['op'] in phase_ops:
            lines.append(f"{row['op_id']} {row['op']} {row['unit']}: {row['note']}")
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run')
    parser.add_argument('--plans', type=Path)
    parser.add_argument('--phase', type=int, choices=(1, 2))
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--revert', metavar='OP_ID')
    parser.add_argument('--revert-all', action='store_true')
    parser.add_argument('--clean-verdicts', action='store_true',
                        help='Remove unverifiable verifier attempts without web search written after the quota failure')
    parser.add_argument('--since', default=CODEX_LIMIT)
    parser.add_argument('--until')
    parser.add_argument('--restates', action='store_true', help='List restate proposals only')
    args = parser.parse_args()
    try:
        if args.revert or args.revert_all:
            for action, drift in revert(args.run, None if args.revert_all else args.revert):
                print(f'reverted {action}' + (f' (changed since: {", ".join(drift)})' if drift else ''))
        elif args.clean_verdicts:
            removed = clean_verdicts(args.run, args.since, args.until, args.dry_run)
            for row in removed:
                print(f"{'would remove' if args.dry_run else 'removed'} {row['unit']} {row['time']} {row['evidence']}")
            print(f'{len(removed)} verifier attempts')
        elif args.restates:
            _, _, _, restates, _ = resolve(load_plans(args.plans))
            for row in restates:
                print(f"{row['op_id']} {row['unit']}: {' '.join(row['new_statement'].split())}")
        elif args.plans and args.phase:
            print(report(execute_phase(args.run, args.plans, args.phase, args.dry_run), args.phase, args.dry_run))
        else:
            parser.error('Give --plans and --phase, --revert, --revert-all, --clean-verdicts or --restates')
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
