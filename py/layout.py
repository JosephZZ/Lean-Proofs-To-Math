"""Shared layout rules for initial and local map v2 builds."""
import json

from layout_rules import bucket_children, child_index, collapse

K = 5
TAU = 3000
CAP = 8


def layout(raw, pinned, *, preserve=(), stage=lambda _: None):
    children = child_index(raw)
    protected = {unit for unit, row in raw.items() if pinned and any(e in pinned for e in row[0])}
    # A pinned unit may neither disappear into its child nor absorb its parent.
    protected |= {raw[unit][2] for unit in protected}
    units, _ = collapse(raw, children, protected | set(preserve))
    # navsteps2 allocates buckets from -1. Reserve a non-negative temporary ID
    # for any existing boundary bucket and restore it after layout.
    aliases = {unit: max(units) + i + 1 for i, unit in enumerate(preserve) if unit < 0}
    if aliases:
        units = {aliases.get(unit, unit): (*row[:2], aliases.get(row[2], row[2]), *row[3:])
                 for unit, row in units.items()}
    stage('chain compression')
    bucket_children(units)
    stage('recursive bucketing')
    if aliases:
        reverse = {alias: unit for unit, alias in aliases.items()}
        # Newly allocated negatives can include the original boundary ID.
        floor = min(min(units), min(aliases))
        reverse.update({unit: floor + unit for unit in units if unit < 0})
        units = {reverse.get(unit, unit): (*row[:2], reverse.get(row[2], row[2]), *row[3:])
                 for unit, row in units.items()}
    return units


def write_units(db, units, *, raw=False):
    table = 'raw_unit' if raw else 'unit'
    db.executemany(f'INSERT INTO {table} VALUES (?,?,?,?,?,?)', (
        (unit, parent, total, own, kind, json.dumps(exits))
        for unit, (exits, _, parent, total, own, kind, _) in units.items()
    ))
    if not raw:
        db.executemany('INSERT INTO membership VALUES (?,?)', (
            (member, unit) for unit, (_, members, *_) in units.items() for member in members
        ))
