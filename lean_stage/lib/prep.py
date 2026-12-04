"""Prepare a LIB run: theorem-library entries as pseudo-leaf units for the write-mode Lean one pass.

The run's map and store are copies of TR3's (the canonical live tree). In the copy every real unit is set to
`passed` so the scheduler only sees the pseudo units; each entry becomes unit U0.9.<k> (under the section U0.9)
whose target is the entry's own Lean declaration, whose paper is our appendix text (statement + proof) and whose
plan names what the original declaration directly uses (through its own generated auxiliaries). Its state starts
at `back`: back-translation of our statement → Lean prover following our proof → verify (fidelity statement-only)
→ one editor patch → close. Entries outside --enable stay `draft` (never dispatched); `enable.py` flips them later.

usage: prep.py RUN ENTRIES.json [--enable NAME ...|--enable-file F]   (run from the repro checkout)
An entry may carry its own `correspondence` list (human/lean pairs); then the owner unit's is not read."""
import argparse, json, shutil, sqlite3, sys
from pathlib import Path
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / 'py'))
import nav, store, lean_verify, pipeline  # noqa: E402

SOURCE = REPO / 'runs' / 'TR3'
DEST = {'theorems': 'theorem_library', 'definitions': 'definition_library', 'bookkeeping': 'bookkeeping'}


def copy_db(src, dst):
    with sqlite3.connect(f'file:{src}?mode=ro', uri=True, timeout=600) as a, sqlite3.connect(dst) as b:
        a.backup(b)


def helper(name, target):
    return lean_verify.is_target_helper(name, {target})


def direct_uses(proof, target):
    """Declarations the target uses, looking through its own generated auxiliaries and private helpers."""
    root = proof.resolve(target)
    seen, todo, found = {root}, [root], []
    while todo:
        node = todo.pop()
        for other in proof.neighbors(node):
            other = int(other)
            if other in seen:
                continue
            seen.add(other)
            label = proof.label(other)
            if helper(label, target):
                todo.append(other)
            else:
                found.append(label)
    return found


def owner_correspondence(run, uid):
    path = REPO / 'runs' / run / 'units' / uid / 'state.json'
    if not path.exists():
        return []
    s = json.loads(path.read_text())
    editor = ((s.get('closing') or s.get('confirmed') or {}).get('confirmed') or s.get('confirmed') or {}).get('editor') or {}
    return editor.get('correspondence') or []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('run'); ap.add_argument('entries')
    ap.add_argument('--enable', nargs='*', default=[]); ap.add_argument('--enable-file')
    ap.add_argument('--append', action='store_true',
                    help='add entries to an already prepared run (uses its own map/store copies; no TR3 needed)')
    a = ap.parse_args()
    run = REPO / 'runs' / a.run
    entries = json.loads(Path(a.entries).read_text())
    enable = set(a.enable) | (set(Path(a.enable_file).read_text().split()) if a.enable_file else set())
    if a.append:
        append(run, entries, enable)
        return
    if run.exists():
        sys.exit(f'{run} exists')
    (run / 'map').mkdir(parents=True)
    (run / 'units').mkdir()
    copy_db(SOURCE / 'map' / 'index.sqlite', run / 'map' / 'index.sqlite')
    shutil.copy2(SOURCE / 'map' / 'uses.bin', run / 'map' / 'uses.bin')
    copy_db(SOURCE / 'store.sqlite', run / 'store.sqlite')
    manifest = json.loads((SOURCE / 'manifest.json').read_text())
    manifest.pop('transcribe', None)  # the patch edits the entry text only; no appendix of its own
    manifest.setdefault('revisions', []).append(dict(field='lib_run', note='theorem-library re-proof run; '
                                                     'manifest copied from TR3 without transcribe'))
    (run / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
    pipeline.configure(run)  # nav.INDEX / store.DB point at the copies
    db = sqlite3.connect(run / 'store.sqlite')
    db.execute("UPDATE units SET status='passed' WHERE status IN ('skeleton','active')")
    library = dict(db.execute('SELECT name,library FROM library_names'))
    bound = {n for n, in db.execute('SELECT name FROM unit_names')}
    record = store.FIELDS | dict(theorems=['_lib_section'], kind=store.SECTION, statement='Theorem-library re-proofs')
    db.execute('INSERT INTO units VALUES (?,?,?,?)', ('U0.9', 'U0', 'passed', json.dumps(record)))
    kept, skipped = add_units(run, db, entries, enable, library, bound, [])
    db.commit()
    (run / 'entries.json').write_text(json.dumps(dict(units=kept, skipped=skipped), ensure_ascii=False, indent=1) + '\n')
    print(len(kept), 'units;', len(skipped), 'skipped;', sum(k['enabled'] for k in kept), 'enabled')
    for s in skipped[:10]:
        print('SKIP', *s)


def append(run, entries, enable):
    """Add entries as further U0.9.<k> units of a prepared run (no other unit's status is touched)."""
    if not (run / 'entries.json').exists():
        sys.exit(f'{run} is not a prepared LIB run')
    old = json.loads((run / 'entries.json').read_text())
    pipeline.configure(run)
    db = sqlite3.connect(run / 'store.sqlite', timeout=600)
    library = dict(db.execute('SELECT name,library FROM library_names'))
    bound = {n for n, in db.execute('SELECT name FROM unit_names')}
    kept, skipped = add_units(run, db, entries, enable, library, bound, old['units'])
    db.commit()
    (run / 'entries.json').write_text(json.dumps(dict(units=old['units'] + kept, skipped=old['skipped'] + skipped),
                                                 ensure_ascii=False, indent=1) + '\n')
    print('appended', len(kept), 'units;', len(skipped), 'skipped')
    for s in skipped[:10]:
        print('SKIP', *s)


def add_units(run, db, entries, enable, library, bound, existing):
    kept, skipped = [], []
    with nav.open_map() as proof:
        for e in entries:
            name = e['name']
            try:
                node = proof.resolve(name)
                _, original = proof.full_source(node)
                skel = lean_verify.skeleton(original, name)
            except Exception as error:
                skipped.append((name, f'no Lean source: {error}'[:200])); continue
            if name in bound:
                skipped.append((name, 'is a unit theorem')); continue
            rows, references = [], []
            for dep in dict.fromkeys(direct_uses(proof, name)):
                row = proof.query('SELECT project FROM decl WHERE name=?', dep).fetchone()
                if not row or not row[0]:
                    rows.append(dict(name=dep, destination='mathlib'))
                elif dep in library:
                    rows.append(dict(name=dep, destination=DEST[library[dep]]))
                    if library[dep] == 'theorems':
                        references.append(dep)
                else:
                    references.append(dep)
            deps = {r['name'] for r in rows} | set(references)
            # Entries transcribed outside a unit (e.g. LIBC: project-internal Lib declarations) bring their own
            # correspondence; LIB1-style entries take the owner unit's, restricted to the plan's names.
            own = e.get('correspondence')
            corr = [dict(human='The statement of this entry', lean=name)] + (
                [c for c in own if c.get('lean') != name] if own is not None else
                [c for c in owner_correspondence(e['run'], e['owner']) if c.get('lean') in deps])
            text = f"**Statement.** {e['statement']}\n\n**Proof.** {e['proof']}"
            plan = dict(statement=e['statement'], precise_statement=e['statement'], core_idea='',
                        proof_outline=e['proof'], children=[], existing=[], references=references,
                        rows=rows, library=[])
            editor = dict(statement=e['statement'], precise_statement=e['statement'], core_idea='', key_formulas=[],
                          paper=text, insights='', importance=2, child_grades=[], correspondence=corr, library=[],
                          report_handled=True, report_response='')
            uid = f'U0.9.{len(existing) + len(kept) + 1}'
            fields = {k: plan[k] for k in ('statement', 'precise_statement', 'references', 'rows', 'children',
                                           'existing', 'library')}
            rec = store.FIELDS | fields | dict(theorems=[name], importance=2, coverage=rows, paper_proof=text,
                                               library_entry=dict(level=e['level'], owner=e['owner'],
                                                                  owners=e['owners'], run=e['run']))
            status = 'skeleton' if name in enable else 'draft'
            db.execute('INSERT INTO units VALUES (?,?,?,?)', (uid, 'U0.9', status, json.dumps(rec)))
            db.execute('INSERT INTO unit_names VALUES (?,?)', (name, uid))
            state = pipeline.initial_state() | dict(
                stage='back', sent={}, retries={}, scheduler_started=True, write_plan=plan, skeleton=skel,
                confirmed=dict(editor=editor, plan=plan), translations={}, translation_errors=[], editor_errors=[],
                library_entry=dict(name=name, level=e['level'], owner=e['owner']))
            (run / 'units' / uid).mkdir()
            (run / 'units' / uid / 'state.json').write_text(json.dumps(state, ensure_ascii=False, indent=2) + '\n')
            kept.append(dict(unit=uid, name=name, level=e['level'], owner=e['owner'], enabled=name in enable,
                             deps=len(deps), proof_chars=len(e['proof'])))
    return kept, skipped


if __name__ == '__main__':
    main()
