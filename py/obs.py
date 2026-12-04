"""Generate the ten-row initial observation package without a model."""
import target
import argparse
from contextlib import ExitStack
import json

from dependency_stats import cached_summary, render
from nav import DEFINITIONS, annotate, open_map, present_navigation
from nav_presentation import Presentation
from rebuild import BASE
from source import PROJECT
from store import NAV_PRESENTATION_ROLES, SECTION, Store


def present_observation(data, proof, store, db, summaries, stats_cache=None):
    presentation = Presentation(proof, store, db)
    rows = data['rows']
    multi = len(summaries) > 1
    output = {key: presentation.visit(value, fold=False) for key, value in rows.items()
              if key not in {'5', '6', '7', '10'}}
    for key, action in [('5', 'unit'), ('6', 'direct'), ('7', 'usedby')]:
        values = rows[key] if multi else [rows[key]]
        presented = [present_navigation(action, value, proof, store, db, presentation=presentation)
                     for value in values]
        output[key] = presented if multi else presented[0]
    stats = [render(proof, summary, store, db, presentation, stats_cache) for summary in summaries]
    output['10'] = stats if multi else stats[0]
    return presentation.with_notes(data | dict(rows={key: output[key] for key in rows}))


def refresh_observation(data, *, stats_cache=None, allow_lean=None):
    """Apply current navigation presentation to the saved observation."""
    store = Store()
    with open_map(allow_lean=allow_lean) as proof, store.connect() as db:
        unit = store.unit(data['unit'], db)
        summaries = [cached_summary(proof, proof.resolve(name), stats_cache) for name in unit['theorems']]
        return present_observation(data | {'rows': annotate(data['rows'], store, db)},
                                   proof, store, db, summaries, stats_cache)


def observation(unit_id, *, stats_cache=None, allow_lean=None, role='splitter'):
    store = Store()
    with open_map(allow_lean=allow_lean) as proof, ExitStack() as stack:
        unit = store.unit(unit_id)
        theorems = unit['theorems']
        declarations = [proof.resolve(name) for name in theorems]
        summaries = [cached_summary(proof, node, stats_cache) for node in declarations]
        db = stack.enter_context(store.connect())
        sources = [proof.full_source(node)[1] for node in declarations]
        definitions = []
        seen = set()
        for source in sources:
            for name in source.signature_names():
                if name in seen:
                    continue
                seen.add(name)
                row = proof.query('SELECT kind,file FROM decl WHERE name=?', name).fetchone()
                if row and row[0] in DEFINITIONS and row[1] and (PROJECT / 'src' / row[1]).is_file():
                    definitions.append(proof.source_record(name, DEFINITIONS))
        ancestors = []
        parent = unit['parent']
        while parent:
            ancestor = store.unit(parent, db)
            ancestors.append({key: ancestor[key] for key in ('id', 'statement', 'core_idea')}
                             | ({'kind': SECTION} if ancestor['kind'] == SECTION else {}))
            parent = ancestor['parent']
        # Section nodes are transparent: siblings and the creating parent are found through them.
        real_parent = store.real_parent(unit_id, db) if unit['parent'] else None
        lean_parent = store.lean_parent(unit_id, db) if unit['parent'] else None
        siblings = [dict(id=sibling, statement=store.unit(sibling, db)['statement'])
                    for sibling in (store.unit_children(real_parent, db) if real_parent else ())
                    if sibling != unit_id]
        other_users = [dict(id=id, statement=store.unit(id, db)['statement'], role=role)
                       for id, role in db.execute('SELECT source,role FROM edges WHERE target=? ORDER BY source',
                                                  (unit_id,)) if id != lean_parent]
        # A multi-theorem unit gets per-theorem data in rows 2, 4, 5, 6, 7 and 10.
        rows = {
            '1': dict(statement=unit['statement'], parent_role=unit['parent_role']) if unit['parent'] else None,
            '2': proof.statements(theorems),
            '3': definitions,
            '4': [source.text for source in sources],
            '5': [proof.unit(proof.label(proof.owner(node))) for node in declarations],
            '6': [proof.direct(node) for node in declarations],
            '7': [proof.neighborhood(name, True) for name in theorems],
            '8': dict(ancestors=ancestors[::-1], siblings=siblings, other_users=other_users),
            '9': target.note_text(),
            '10': [render(proof, stats, store, db, cache=stats_cache) for stats in summaries],
        }
        if len(theorems) == 1:
            for key in ('2', '4', '5', '6', '7', '10'):
                rows[key] = rows[key][0]
        data = dict(unit=unit_id, statement=unit['statement'], importance=unit['importance'],
                    rows=annotate(rows, store, db))
        return present_observation(data, proof, store, db, summaries, stats_cache) if role in NAV_PRESENTATION_ROLES else data


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('unit')
    parser.add_argument('--role', choices=sorted(NAV_PRESENTATION_ROLES | {'lean_prover'}),
                        default='splitter')
    args = parser.parse_args()
    print(json.dumps(observation(args.unit, role=args.role), ensure_ascii=False, indent=2))
