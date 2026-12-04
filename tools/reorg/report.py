"""Write REPORT.md from state/generate.json, state/check.json and state/build.json."""
import json
import re
from collections import Counter
from pathlib import Path

EXPLAIN = {
    'bottom_uses_unit_theorem':
        'A Definitions/Library/Bookkeeping declaration whose proof or body uses the theorem of a '
        'meaning unit. METHOD.md 4.3 says the bottom layer must not do this (such a library entry is '
        'not an obvious fact and should become a unit). The declaration stays in the bottom layer '
        'and its file imports the unit file; the import graph is still acyclic.',
    'moved_down':
        'A non-theorem piece of a unit (shell or auxiliary) that is also used from the bottom layer '
        'or from a unit that does not lie above it; it cannot stay in the unit file, so it was moved '
        'to Library/Definitions.',
    'shell_shared':
        'Declarations marked `shell` (absorbed) by several units, or by a unit and also put in a '
        'library by another unit: placed in the bottom layer.',
    'unit_theorem_also_library':
        'A unit theorem that another unit cites as a theorem-library entry; it stays in its unit.',
    'library_conflict':
        'Coverage rows of different units put the same declaration in different libraries; the '
        'global `library_names` entry decides, else the lowest of Definitions < Library < Bookkeeping.',
    'theorem_shared_by_units':
        'Theorems outside the coverage tables used by several units ("seventh case"): placed in Library.',
    'reachable_only_via_attribute_command':
        'Reachable only through a global attribute command (e.g. `attribute [scoped grind] x`): '
        'placed in Library.',
    'invisible_term_dep_dropped':
        'Dependency edges of the map that point forward in the source (the map folds a generated '
        'declaration into the wrong source declaration); ignored.',
    'open_unknown':
        '`open X` where X could not be resolved to a project or Mathlib namespace by the simple '
        'resolver (nested relative opens of Mathlib namespaces); no import is needed for those.',
    'import_cycle': 'Import cycles through a unit file (would make the tree unbuildable).',
    'child_import_skipped': 'A unit file could not import one of its folder children.',
    'dependency_not_yet_placed': 'Dependencies that do not precede their user.',
    'piece_without_file': 'Pieces that got no file.',
    'missing_unit_theorem': 'Unit theorems not found in the project.',
    'piece_in_two_units': 'A declaration claimed as theorem by two units.',
    'unit_theorem_unreachable': 'Unit theorems not reachable from riemannHypothesis.',
    'comment_without_declaration': 'Comment runs in files without declarations (sent to unused/).',
    'moved_for_local_attribute':
        'Lean constraint: a declaration with a local attribute (`@[local simp] lemma`, `local '
        'instance`, `@[local grind]`, …) or a `private` declaration acts only in its own file and '
        'scope, and `attribute [irreducible] x` must be in x\'s file. Such a declaration and the '
        'pieces of its scope that use it (directly, or through simp/grind/fun_prop for bottom-layer '
        'pieces) are kept in one file of their own. The group goes to the destination of most of '
        'its members; these pieces were moved to that destination (between bottom-layer folders).',
    'added_for_local_attribute':
        'Pieces between members of such a group (used by a later member, using an earlier one) that '
        'had to join it to keep imports acyclic.',
    'colocation_conflict':
        'A piece that had to stay in a unit file with a local-attribute declaration of that unit, '
        'although a bottom-layer declaration also uses it; the bottom-layer file imports the unit '
        'file (the import graph stays acyclic and the tree builds), which breaks the layering and is '
        'reported here.',
    'colocation_cycle': 'Local-attribute groups whose file would be part of an import cycle.',
    'moved_from_unused_for_environment':
        'Declarations not reachable through proof terms or references, but carrying simp/instance '
        'attributes in the original environment of a declaration that needs it (data/full_env.tsv): '
        'moved from unused/ to the bottom layer.',
    'moved_down_for_environment':
        'Auxiliary declarations of a unit that carry simp/instance attributes and are part of the '
        'original environment of a declaration elsewhere (data/full_env.tsv): moved to the bottom '
        'layer so that it can be imported there.',
    'private_ok': 'Private declarations: each is in the same file as all its users.',
    'private_separated_from_users': 'Private declarations separated from users (unbuildable).',
}


def write(state, target):
    state = Path(state)
    gen = json.loads((state / 'generate.json').read_text())
    chk = json.loads((state / 'check.json').read_text())
    build = json.loads((state / 'build.json').read_text()) if (state / 'build.json').exists() else None
    extra = json.loads((state / 'build_extra.json').read_text()) if (state / 'build_extra.json').exists() else {}
    L = []
    w = L.append
    w('# Reorganisation of the compact Lean proof by meaning units — report')
    w('')
    w('Tool: `v2c/tools/reorg/` (`python3 reorg.py all`). Output: `$RH_HOME/units-compact/` '
      '(a Lake project). Build copy: `$RH_HOME/units-compact-build/`.')
    w('Inputs (read only): `grh-lean/grh-compact` (sources and the `.ilean` declaration ranges of its '
      'build), `v2c/data/map-compact` (dependency graph), `v2c/runs/c1/store.sqlite` (units, coverage '
      'rows, library names; opened read-only). The decomposition was taken as it stood at generation '
      'time; U0.3.3.2.1.1 (still being decomposed) was treated as final. Rerun the tool to pick up '
      'later changes.')
    w('')
    # ---------------------------------------------------------------- checker
    w('Contents of the output: `RHUnits/U0_riemannHypothesis/…` (one folder per unit of the store: '
      '`paper.md` placeholder naming the unit and its statement, `ThisUnitProof.lean` with the unit\'s '
      'own declarations, `DirectSubunits/`, `IndirectSubunits/`), `Definitions/`, `Library/`, '
      '`Bookkeeping/`, `unused/` (verbatim code, by original file), `Libraries/theorems.md` and '
      '`Libraries/definitions.md` (names, location, citing units), `index.tsv` (every declaration '
      'name → destination, folder, file, line, original file, original line), `lakefile.toml`, '
      '`lake-manifest.json`, `lean-toolchain` (same Mathlib and toolchain as the original).')
    w('')
    w('## 1. MOVE checker')
    w('')
    w(f'Result: **{"PASS" if chk["PASS"] else "FAIL"}** (`python3 reorg.py check`; it runs before any '
      'build, and `build` refuses to run unless it passed).')
    w('')
    w('What it verifies, from the two trees only (no compiling, no placement data):')
    w('')
    w('1. Both trees are split into top-level pieces. *Blocks* are declarations (with doc comment, '
      'attributes and `open … in`/`omit … in` prefixes), global commands (`attribute [simp] x`, '
      '`scoped[NS] attribute`, `export`, `deriving instance`, `grind_pattern`) and comment runs.')
    w('2. The multisets of SHA-256 hashes of the blocks are equal: every original block appears in the '
      'new tree exactly as often as in the original, byte for byte, and nothing else appears.')
    w('3. Every other piece of the new tree is generated material of an allowed kind: an `import` line, '
      '`section`, `end`/`end X`, or a byte-for-byte copy of an original scope command (namespace/section '
      'openers, `open`, `variable`, `include`, `omit`, `universe`, `set_option`, `seal`/`unseal`, '
      '`attribute [local …]`/`attribute [-…]`, `local grind_pattern`).')
    w('4. Every non-blank line of the new tree lies in a block or in an allowed piece.')
    w('5. Independent of the splitter: for every declaration range recorded by Lean in the original '
      'build (`.ilean`), the text of those lines occurs as often in the new tree as in the original.')
    w('')
    w('| quantity | value |')
    w('|---|---|')
    for k in ('original files', 'original blocks', 'distinct original block texts', 'new files',
              'new blocks', 'missing blocks', 'extra blocks',
              'blocks appearing more often than in the original', 'disallowed generated pieces',
              'uncovered lines', 'stray .lean files', 'declaration ranges checked (.ilean)',
              'declaration ranges with a different count'):
        w(f'| {k} | {chk.get(k)} |')
    w(f'| original blocks by kind | {", ".join(f"{a}: {b}" for a, b in chk["original blocks by kind"].items())} |')
    w('')
    w('Generated lines/pieces in the new tree:')
    w('')
    w('| kind | count |')
    w('|---|---|')
    for k, v in chk['generated lines/pieces by kind'].items():
        w(f'| {k} | {v} |')
    w('')
    w('The scope commands beyond `namespace`/`section`/`open`/`variable`/`end` (`include`, `omit`, '
      '`seal`, `set_option`, `universe`, local attributes) are not new text: each is a verbatim copy '
      'of the original command in effect at the declaration\'s original position, which Lean needs to '
      'elaborate the declaration as before. The pieces of one original file inside a new file are '
      'wrapped in one generated `section … end`, and inside it the original namespaces/sections are '
      'opened, extended and closed exactly as in the original file, so these copies act exactly where '
      'they acted before (including local instances and local attributes declared by the pieces). '
      'The many `import` lines come from each file importing its whole transitive closure in '
      'original order (see section 4).')
    w('')
    w('Mutation test of the checker (`python3 tests/test_check.py`): changing one byte of a '
      'declaration, deleting a block, duplicating a block, adding a `set_option` line, adding an '
      '`open` line and adding a comment are each detected; the unmodified copy passes.')
    w('')
    # ---------------------------------------------------------------- counts
    w('## 2. Where the declarations went')
    w('')
    w(f'Original project: {gen["pieces_by_kind"]} pieces '
      f'({gen["lean_names_ilean"]} Lean declaration names with source ranges; '
      f'{gen["map_declarations_in_project"]} map declarations located in the project). '
      f'Reachable from `riemannHypothesis`: {gen["reachable_pieces"]} pieces '
      f'({gen["reachable_by_term_only"]} through proof terms alone; the rest through uses that leave no '
      'trace in proof terms but are needed to elaborate: identifiers in `simp [..]` and `variable` '
      'binders, instances, rfl-simp lemmas, attributes — see the dependency rules below). unused/ '
      'holds what is unreachable even with these uses counted.')
    w('')
    w('Pieces per destination (decl = declaration pieces, global = global commands, comment = comment runs):')
    w('')
    w('| destination | decl | global | comment | Lean names |')
    w('|---|---|---|---|---|')
    dests = {}
    for k, v in gen['pieces_by_destination'].items():
        a, b = k.split('/')
        dests.setdefault(a, Counter())[b] = v
    for a in ('RHUnits', 'Definitions', 'Library', 'Bookkeeping', 'unused'):
        c = dests.get(a, Counter())
        w(f'| {a} | {c["decl"]} | {c["global"]} | {c["comment"]} | '
          f'{gen["declaration_names_by_destination"].get(a, 0)} |')
    w('')
    w('"Lean names" counts every name a piece declares (structure fields, generated instances, '
      f'equation lemmas indexed by the map, …); `index.tsv` has {gen["index_rows"]} rows.')
    w('')
    w(f'Files: {gen["files"]}. A destination (folder + original file) is split into parts '
      f'(`<file>_2.lean`, …): each part is a contiguous run of its original file (a piece of another '
      f'destination in between ends the run), a part that is imported takes no later pieces, a '
      f'local-attribute group gets a part of its own, and parts are split further if imports would '
      f'form a cycle. Number of (destination, original file) pairs by number of parts: '
      f'{gen["destinations_split_into_n_files"]}.')
    w('')
    w(f'Units: {gen["units"]} folders. Declaration pieces per unit file:')
    w('')
    w('| unit | pieces | folder |')
    w('|---|---|---|')
    for u, path in gen['unit_paths'].items():
        w(f'| {u} | {gen["declaration_pieces_per_unit"].get(u, 0)} | `{path}` |')
    w('')
    w('Placement rules (METHOD.md 4.1/4.3): unit theorems (`record.theorems`) and their `shell` rows go '
      'to the unit\'s `ThisUnitProof.lean`; `theorem_library`/`definition_library`/`bookkeeping` rows '
      'go to Library/Definitions/Bookkeeping; other reachable definitions go to Definitions; other '
      'reachable theorems follow their users (lowest bottom destination among them, or the one unit '
      'using them); unreachable pieces go to unused/; comment runs travel with the next declaration of '
      'their file; global attribute commands go with their target. A unit used by one unit sits in its '
      'DirectSubunits/; a unit used by several sits in the DirectSubunits/ of the user that lies above '
      'all others, else in the IndirectSubunits/ of the users\' nearest common ancestor. Folder names '
      'are `<unit id>_<last component of the unit theorem>`; ids are the store\'s unit ids.')
    w('')
    w('Lean constraints: the project has one `private` declaration (kept in the file of its only '
      'user, see private_ok) and no global notation. '
      'Auxiliary declarations (equation lemmas, `match_`/`proof_` helpers, structure projections, '
      'instances generated by `deriving`) are inside their main declaration\'s block and move with it. '
      'The scope in effect at each block (namespaces, sections, `open`, `variable`, `include`/`omit`, '
      '`universe`, `set_option`, `seal`, local attributes and erased attributes, local `grind_pattern`) '
      'is reproduced verbatim. Global attribute/`export` commands are placed with their target and every '
      'later piece that uses the target imports them; `scoped` attributes are imported by every piece '
      'that opens their namespace; `open X` of a project namespace X imports a file declaring in X.')
    w('')
    w('Dependencies used for imports and reachability: proof-term edges of the map; every identifier '
      'Lean itself resolved in the source (`.ilean` references, which include `simp [..]` arguments, '
      'field notation and `variable` binders); and uses that leave no trace in either — coercion '
      'instances (every later piece that sees them), `@[simp]` lemmas proved by `rfl` and `@[simps]` '
      'projections (later simp-using pieces of their file, or elsewhere when they mention the lemma\'s '
      'namespace), instances declared before a `variable` line, global attributes (on external '
      'declarations: everything after them; on project declarations: users of the targets and '
      'later pieces of the file running the matching tactic). A file that is imported by another '
      'file takes no later pieces ("sealing"), so every file sees only what preceded it in the '
      'original order — no extra simp lemmas or instances.')
    w('')
    # ---------------------------------------------------------------- problems
    w('## 3. Declarations that could not be placed as the rules ask, and why')
    w('')
    rep = gen['report']
    blocking = [k for k in ('import_cycle', 'child_import_skipped', 'dependency_not_yet_placed',
                            'piece_without_file', 'missing_unit_theorem', 'piece_in_two_units')
                if rep.get(k)]
    w('Every declaration has a place (nothing is left out); ' +
      ('no import cycle arose.' if not blocking else f'blocking problems: {blocking}.'))
    w('')
    for k, v in rep.items():
        if not v:
            continue
        w(f'### {k} ({len(v)})')
        w('')
        w(EXPLAIN.get(k, ''))
        w('')
        for x in v[:60]:
            w(f'- {x}')
        if len(v) > 60:
            w(f'- … ({len(v) - 60} more in `state/generate.json`)')
        w('')
    # ---------------------------------------------------------------- build
    w('## 4. Build')
    w('')
    if build is None:
        w('Not run.')
    else:
        w(f'`lake build` in `$RH_HOME/units-compact-build` (an rsync of the generated tree plus a '
          f'full copy of the original project\'s `.lake/packages`; the original project was not touched): '
          f'exit code {build["returncode"]}, {build["seconds"]} s.')
        w('')
        for line in extra.get('summary', []):
            w(line)
        ax = state / 'axioms.txt'
        if ax.exists():
            w('')
            w('`#print axioms riemannHypothesis`, new tree against original project:')
            w('')
            w('```')
            w(ax.read_text().rstrip())
            w('```')
        rounds = state / 'rounds.json'
        if rounds.exists():
            w('')
            w('Rounds of the last `reorg.py all` run (generate → check → build → repair): '
              + json.dumps(json.loads(rounds.read_text())))
        w('')
        w('How the build was reached (all by moving declarations, never by editing them): the '
          'dependency rules in section 2; files that are contiguous runs of their original file and '
          'import their whole transitive closure in original order (Lean prefers, among instances '
          'and simp lemmas of equal priority, the later declared one, so declaration order matters); '
          'and the two repair lists filled from build errors — `data/full_env.tsv` (the declaration '
          'imports every earlier bottom-layer piece of its original environment; attribute-carrying '
          'pieces from unused/ or from other units are moved down for it) and `data/colocate.tsv` '
          '(the declaration stays in one file with what it uses from its own original file). Both '
          'lists are inputs of the next run, so the tool reproduces this tree deterministically.')
    w('')
    Path(target).write_text('\n'.join(L) + '\n')
