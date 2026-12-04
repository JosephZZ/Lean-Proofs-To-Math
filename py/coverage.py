"""Normalize and validate destinations for every direct Lean dependency."""
import argparse
from collections import defaultdict
from functools import cache
import json
from pathlib import Path
import re

from nav import DEFINITIONS, THEOREMS, open_map
from rebuild import BASE
from store import Store

DESTINATIONS = {'child_unit', 'existing_unit', 'theorem_library', 'definition_library', 'bookkeeping',
                'mathlib', 'shell'}
UNIT_DESTINATIONS = {'child_unit', 'existing_unit'}
REVIEW_LINES = 3000
DUPLICATE_OVERLAP = 0.8
THEOREM_NAME = re.compile(r'^(?:theorem|lemma|thm)\s+(?:«[^»]+»|[^\s({\[⦃:])+')


def reachable(proof, roots, targets, *, reverse=False):
    seen = set(roots)
    pending = list(roots)
    remaining = set(targets) - seen
    while pending and remaining:
        node = pending.pop()
        for dependency in (proof.neighbors(node, reverse=True) if reverse else proof.neighbors(node)):
            if dependency not in seen:
                seen.add(dependency)
                remaining.discard(dependency)
                pending.append(dependency)
    return set(targets) - remaining


def exceeds_review_size(proof, node, threshold):
    pending = [node]
    seen = {node}
    lines = 0
    while pending:
        batch = pending[-500:]
        del pending[-len(batch):]
        lines += proof.query(
            f"SELECT coalesce(sum(own),0) FROM dom WHERE id IN ({','.join('?' for _ in batch)})",
            *batch).fetchone()[0]
        if lines > threshold:
            return True
        for item in batch:
            for neighbor in proof.neighbors(item):
                if neighbor not in seen:
                    pending.append(neighbor)
                    seen.add(neighbor)
    return False


def wrappers(proof, units, candidates):
    """Find candidates with a nonempty dependency path to a proposed unit."""
    if not candidates:
        return set()
    roots = {parent for unit in units for parent in proof.neighbors(unit, reverse=True)}
    return reachable(proof, roots, candidates, reverse=True)


def duplicate_notes(proof, children, root, owner=None):
    """Compare new children against the current run's unit theorems."""
    if not children:
        return []
    repo = Store()
    with repo.read() as db:
        established = repo.established_bindings(db)
        # Look through section nodes to the unit whose decomposition created the child.
        child_names = [(repo.lean_parent(uid, db), name) for uid, name in db.execute("""
            SELECT u.id,n.name FROM units u JOIN unit_names n ON n.unit=u.id WHERE u.parent IS NOT NULL
        """).fetchall()]
        child_names = [(parent, name) for parent, name in child_names
                       if parent and db.execute('SELECT 1 FROM edges e JOIN unit_names n ON n.unit=e.target '
                                                'WHERE e.source=? AND n.name=?', (parent, name)).fetchone()]
        draft_children = list(repo.draft_children(db))
    children = {name: node for name, node in children.items() if name not in established}
    if not children:
        return []
    if owner is None:
        owner = established.get(proof.label(root))

    @cache
    def resolve(name):
        try:
            return proof.resolve(name)
        except ValueError:
            return None

    references = []
    for name, uid in sorted(established.items()):
        if (node := resolve(name)) is not None:
            references.append((node, name, uid, False))
    drafts = {(uid, node) for uid, name in draft_children
              if (node := resolve(name)) is not None}
    for uid, node in sorted(drafts):
        name = proof.label(node)
        if name not in established:
            references.append((node, name, uid, True))
    if not references:
        return []

    unit_children = defaultdict(set)
    for uid, name in child_names:
        if (node := resolve(name)) is not None:
            unit_children[uid].add(node)

    nodes = set(children.values()) | {node for node, *_ in references}
    dependencies = {node: set(proof.neighbors(node)) for node in nodes}
    adjacent = sorted(set().union(*dependencies.values()))
    project = set()
    for start in range(0, len(adjacent), 800):
        batch = adjacent[start:start + 800]
        project.update(node for node, in proof.query(f'''
            SELECT id FROM decl WHERE project=1 AND id IN ({','.join('?' for _ in batch)})
        ''', *batch))
    for deps in dependencies.values():
        deps.intersection_update(project)

    signatures = {}
    for node in nodes:
        row = proof.query('SELECT signature FROM sources WHERE id=?', node).fetchone()
        if row and row[0]:
            text = THEOREM_NAME.sub('', row[0].strip(), count=1).removesuffix(':=')
            signatures[node] = ' '.join(text.split())

    notes = []
    for name, node in children.items():
        deps = dependencies[node]
        signature = signatures.get(node)
        for other, other_name, uid, draft in references:
            if draft and uid == owner and other == node:
                continue
            other_deps = dependencies[other]
            shared = len(deps & other_deps)
            union = len(deps) + len(other_deps) - shared
            overlap = shared / union if union else 0
            identical = node == other or (signature and signature == signatures.get(other))
            subset = not draft and deps and uid in unit_children and deps <= unit_children[uid]
            if overlap >= DUPLICATE_OVERLAP or identical or subset:
                label = f'draft child of {uid}' if draft else uid
                reason = f' (all direct project dependencies are children of {uid})' if subset else ''
                notes.append(f'Possible duplicate: {name} looks like {label} ({other_name}), '
                             f'dependency overlap {overlap:.2f}{reason}. If they state the same result, '
                             'list it under existing (or wait for it) instead of creating a new child.')
    return notes


def check(proof, theorem, proposal, *, review_lines=REVIEW_LINES, external=(), shell_external=None,
          owner=None, advisory=True):
    root = proof.resolve(theorem)
    direct = {item['name']: item for item in (*external, *proof.direct(root))}
    errors = []
    children = proposal.get('children', [])
    child_ids = {}
    for name in children:
        if name in child_ids:
            errors.append(f'Duplicate child: {name}')
            continue
        try:
            child_ids[name] = proof.resolve(name)
        except ValueError as error:
            errors.append(str(error))
    allowed = reachable(proof, [root], child_ids.values()) - {root}
    theorems = {}
    for name, node in child_ids.items():
        if node not in allowed:
            errors.append(f'Child outside the strict dependency closure of {theorem}: {name}')
        kind, = proof.query('SELECT kind FROM decl WHERE id=?', node).fetchone()
        if kind not in THEOREMS:
            errors.append(f'Child is not a theorem: {name}')
        else:
            theorems[proof.label(node)] = node
    rows = {}
    requested_rows = proposal.get('rows', [])
    existing = {row.get('target') for row in requested_rows
                if row.get('destination') == 'existing_unit' and row.get('target')}
    declared_existing = set(proposal.get('existing', existing))
    with Store().connect() as db:
        existing_units = {name for name in declared_existing if db.execute(
            "SELECT 1 FROM unit_names JOIN units ON unit=id WHERE name=? AND status<>'draft'",
            (name,)).fetchone()}
    shells = {row['name'] for row in requested_rows if row['destination'] == 'shell'}
    pending = list(shells & direct.keys())
    expanded = set()
    while pending:
        name = pending.pop()
        if name in expanded or direct[name]['origin'] != 'project':
            continue
        expanded.add(name)
        deps = (*proof.direct(proof.resolve(name)), *(shell_external or {}).get(name, ()))
        for entry in deps:
            direct.setdefault(entry['name'], entry)
            if entry['name'] in shells and entry['name'] not in expanded:
                pending.append(entry['name'])
    project_ids = {name: proof.resolve(name) for name, item in direct.items() if item['origin'] == 'project'}
    unit_ids = set(child_ids.values())
    for name in existing_units:
        try:
            unit_ids.add(proof.resolve(name))
        except ValueError as error:
            errors.append(str(error))
    wrapped = wrappers(proof, unit_ids, set(project_ids.values()))
    for row in requested_rows:
        name, destination = row['name'], row['destination']
        if name not in direct:
            errors.append(f'Unexpected dependency: {name}')
            continue
        if name in rows:
            errors.append(f'Duplicate dependency: {name}')
            continue
        rows[name] = row
        if destination not in DESTINATIONS:
            errors.append(f'Invalid destination for {name}: {destination}')
        mathlib = direct[name]['origin'] == 'mathlib'
        if project_ids.get(name) in wrapped and project_ids.get(name) not in unit_ids and destination != "shell":
            errors.append(f'{name} depends on a used unit and must be shell')
        if direct[name]['kind'] in DEFINITIONS and not mathlib:
            if destination not in {'shell', 'definition_library'}:
                errors.append(f'Definition must go to the definition library: {name}')
        elif destination == 'definition_library' and direct[name]['kind'] not in DEFINITIONS:
            errors.append(f'Declaration is not a definition: {name}')
        if destination == 'mathlib' and not mathlib:
            errors.append(f'Declaration is not from Mathlib: {name}')
        if destination == 'shell' and mathlib:
            errors.append(f'Shell must be a project declaration: {name}')
        if name in child_ids and (destination != 'child_unit' or row.get('target') != name):
            errors.append(f'{name} must be assigned to its child unit')
        if name in existing_units and (destination != 'existing_unit' or row.get('target') != name):
            errors.append(f'{name} must be assigned to its existing unit')
        if destination == 'child_unit' and row.get('target') not in child_ids:
            errors.append(f'Undeclared child for {name}: {row.get("target")}')
        if destination == 'existing_unit' and row.get('target') not in existing_units:
            errors.append(f'Unknown existing unit for {name}: {row.get("target")}')
        if destination in UNIT_DESTINATIONS and not row.get('target'):
            errors.append(f'Missing unit destination target: {name}')
        elif destination in UNIT_DESTINATIONS:
            try:
                target = proof.resolve(row['target'])
                dependency = proof.resolve(name)
                # Since T has an edge directly to D, the path T → D bypasses
                # every proposed unit theorem C except D itself (review r9).
                if target != dependency:
                    errors.append(f'The direct edge to {name} bypasses unit theorem {row["target"]}')
                elif target == root:
                    errors.append(f'Unit destination is {theorem} itself: {name}')
            except ValueError as error:
                errors.append(str(error))
        if destination == 'theorem_library' and not mathlib:
            if exceeds_review_size(proof, proof.resolve(name), review_lines):
                rows[name] = row | dict(status='needs_review')
    for name, info in direct.items():
        if name in rows:
            continue
        if project_ids.get(name) in wrapped:
            errors.append(f'Missing shell dependency: {name}')
        elif info['origin'] == 'mathlib':
            rows[name] = dict(name=name, destination='mathlib', automatic=True)
        elif info['kind'] in DEFINITIONS:
            rows[name] = dict(name=name, destination='definition_library', automatic=True)
        else:
            errors.append(f'Missing dependency: {name}')
    notes = duplicate_notes(proof, theorems, root, owner) if advisory else []
    return dict(theorem=proof.label(root), errors=errors, notes=notes, rows=[rows[n] for n in sorted(rows)])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('theorem')
    parser.add_argument('proposal', type=Path)
    parser.add_argument('--review-lines', type=int, default=REVIEW_LINES)
    args = parser.parse_args()
    try:
        proposal = args.proposal.resolve()
        if not proposal.is_relative_to(BASE) or not proposal.is_file() or proposal.suffix != '.json':
            raise ValueError('Coverage input must be a JSON file under the v2 workspace')
        with open_map() as proof:
            result = check(proof, args.theorem, json.loads(proposal.read_text()), review_lines=args.review_lines)
    except (ValueError, KeyError, TypeError) as error:
        parser.exit(1, f'{error}\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(bool(result['errors']))
