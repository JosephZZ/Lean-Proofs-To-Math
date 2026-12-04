"""Write the new Lake project.

Every output .lean file is
    import Mathlib
    import <the files it depends on>
followed by runs.  A run is a maximal sequence of consecutive pieces that come from the same
original file and the same scope; it is written as

    section                     -- generated, only when the scope is not empty
    <root-frame scope commands of the original file, verbatim>
    namespace A                 -- frame openers, verbatim
    <scope commands of that frame, verbatim>
    ...
    <the pieces, verbatim, separated by blank lines>
    end A                       -- generated
    end                         -- generated

so the namespaces, sections, open, variable, universe, include, omit, set_option, seal, local
attributes in effect at each piece are exactly those in effect at its original position.
"""
import json
import os
import shutil
from collections import defaultdict
from pathlib import Path

import layout as layoutmod
import model as modelmod

LAKEFILE = '''name = "RHUnitsCompact"
defaultTargets = ["Definitions", "Library", "Bookkeeping", "RHUnits", "unused"]
moreLeanArgs = ["--tstack=400000"]

[leanOptions]
autoImplicit = false
relaxedAutoImplicit = false
maxSynthPendingDepth = 3
pp.unicode.fun = true
maxHeartbeats = 4000000

[[require]]
name = "mathlib"
git = "https://github.com/leanprover-community/mathlib4"
rev = "{rev}"

[[lean_lib]]
name = "Definitions"
globs = ["Definitions.+"]

[[lean_lib]]
name = "Library"
globs = ["Library.+"]

[[lean_lib]]
name = "Bookkeeping"
globs = ["Bookkeeping.+"]

[[lean_lib]]
name = "RHUnits"
globs = ["RHUnits.+"]

[[lean_lib]]
name = "unused"
globs = ["unused.+"]
'''


def frame_end(opener):
    w = opener.words
    if w[0] == 'namespace':
        return f'end {w[1]}'
    name = (w[2] if len(w) > 2 else '') if w[0] == 'noncomputable' else (w[1] if len(w) > 1 else '')
    return f'end {name}' if name else 'end'


def scope_key(p):
    q = p.anchor if p.kind == 'comment' and getattr(p, 'anchor', None) is not None else p
    return (q.module, tuple((o.gid if o is not None else -1, tuple(c.gid for c in cmds))
                            for o, cmds in q.scope)), q.scope


class Emitter:
    def __init__(self, M, P, tree, L, store, out):
        self.M, self.P, self.tree, self.L, self.S = M, P, tree, L, store
        self.out = Path(out)
        self.block_line = {}     # piece gid -> (file path, first line)
        self.generated = defaultdict(int)

    def file_text(self, f):
        """Imports, then the pieces in global order with their scopes reproduced incrementally.

        Pieces from one original file share one generated `section … end`; inside it the original
        frames are opened, extended and closed exactly as in the original file, so local
        attributes and local instances keep acting where they acted before."""
        L = self.L
        lines = ['import Mathlib']
        for i in L.imports(f):
            lines.append('import ' + layoutmod.module_name(L.files[i]))
        path = L.files[f]
        stack = []            # emitted frames: [opener piece or None, number of commands emitted]
        module = None

        def close_to(depth):
            while len(stack) > depth:
                opener, _ = stack.pop()
                lines.append('')
                lines.append(frame_end(opener) if opener is not None else 'end')
                self.generated['end'] += 1

        def emit_text(t, tag):
            lines.append('')
            lines.extend(t.split('\n'))
            self.generated[tag] += 1

        for p in L.content.get(f, []):
            q = p.anchor if p.kind == 'comment' and getattr(p, 'anchor', None) is not None else p
            if q.module != module:
                close_to(0)
                module = q.module
                lines.append('')
                lines.append('section')
                self.generated['section'] += 1
                stack.append([None, 0])
            scope = q.scope       # frame 0 is the file root (opener None)
            # deepest emitted frame that is still open at q (same opener)
            keep = 1
            while keep < len(stack) and keep < len(scope) and stack[keep][0] is scope[keep][0]:
                keep += 1
            close_to(keep)
            # extend the innermost kept frame by the commands issued since, then open new frames
            for depth in range(keep - 1, len(scope)):
                opener, cmds = scope[depth]
                if depth >= len(stack):
                    emit_text(opener.text, 'opener: ' + opener.words[0])
                    stack.append([opener, 0])
                done = stack[depth][1]
                for c in cmds[done:]:
                    emit_text(c.text, 'scope command: ' + c.words[0])
                stack[depth][1] = len(cmds)
            lines.append('')
            self.block_line[p.gid] = (path, len(lines) + 1)
            lines.extend(p.text.split('\n'))
        close_to(0)
        return '\n'.join(lines) + '\n'

    def write(self):
        out = self.out
        if out.exists():
            # only ever remove a tree this tool generated
            if not (out / '.reorg-generated').exists():
                raise RuntimeError(f'{out} exists and was not generated by this tool')
            shutil.rmtree(out)
        out.mkdir(parents=True)
        (out / '.reorg-generated').write_text('generated by v2c/tools/reorg\n')
        for f, path in enumerate(self.L.files):
            target = out / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(self.file_text(f))
        self.write_units()
        self.write_libraries()
        self.write_index()
        self.write_project()
        self.write_block_map()

    def write_block_map(self):
        """state/blocks.json: new file -> [(first line, last line, original file, key)]"""
        import json
        out = defaultdict(list)
        for p in self.M.pieces:
            loc = self.block_line.get(p.gid)
            if loc is None:
                continue
            q = p.anchor if p.kind == 'comment' and getattr(p, 'anchor', None) is not None else p
            key = q.names[0] if q.names else str(q.start)
            out[loc[0]].append((loc[1], loc[1] + p.text.count('\n'), q.file, key))
        state = Path(__file__).resolve().parent / 'state'
        state.mkdir(exist_ok=True)
        (state / 'blocks.json').write_text(json.dumps(out))

    # ------------------------------------------------------------------ units
    def write_units(self):
        T = self.tree
        for u, folder in T.paths.items():
            rec = self.S.units[u]['record']
            d = self.out / folder
            (d / 'DirectSubunits').mkdir(parents=True, exist_ok=True)
            theorems = rec.get('theorems') or []
            text = [f'# {u} — {", ".join(f"`{t}`" for t in theorems)}', '']
            if rec.get('statement'):
                text += [rec['statement'], '']
            text += ['*Placeholder: the explanation of this unit (why it holds) comes later.*', '']
            users = sorted(T.users.get(u, ()), key=layoutmod.unit_key)
            if users:
                text += ['Used by: ' + ', '.join(users), '']
            (d / 'paper.md').write_text('\n'.join(text))
        for u, folder in T.paths.items():
            kids = T.folder_children(u)
            if any(T.folder_parent[c][1] == 'IndirectSubunits' for c in kids):
                (self.out / folder / 'IndirectSubunits').mkdir(exist_ok=True)

    # ------------------------------------------------------------------ libraries
    def write_libraries(self):
        P, S = self.P, self.S
        cited = defaultdict(set)
        for uid, u in S.units.items():
            for r in u['record'].get('rows') or []:
                if r['destination'] in ('theorem_library', 'definition_library'):
                    cited[(r['destination'], r['name'])].add(uid)
        d = self.out / 'Libraries'
        d.mkdir(exist_ok=True)
        for kind, fname, title in (('theorem_library', 'theorems.md', 'Theorem library'),
                                   ('definition_library', 'definitions.md', 'Definition library')):
            names = sorted({n for k, n in cited if k == kind})
            lines = [f'# {title}', '',
                     'Names only for now; the plain-language statements come later. Each entry: Lean '
                     'name — where its code is — the units that cite it.', '']
            for n in names:
                p = P.piece_of(n)
                where = self.where(p) if p is not None else 'Mathlib / not in the project'
                units = ', '.join(sorted(cited[(kind, n)], key=layoutmod.unit_key))
                lines.append(f'- `{n}` — {where} — {units}')
            (d / fname).write_text('\n'.join(lines) + '\n')

    def where(self, p):
        loc = self.block_line.get(p.gid)
        return f'{loc[0]}:{loc[1]}' if loc else '?'

    # ------------------------------------------------------------------ index
    def write_index(self):
        M, P = self.M, self.P
        rows = []
        seen = set()
        for p in M.pieces:
            names = {}
            for n in p.names:
                names[n] = None
            for i in M.map_ids_of.get(p.gid, ()):
                names.setdefault(M.map_name[i], None)
            for n in names:
                if n in seen:
                    continue
                seen.add(n)
                loc = self.block_line.get(p.gid)
                if loc is None:
                    continue
                orig = M.decl_line.get(n)
                if orig is None and n in M.map_id and M.map_piece.get(M.map_id[n]) is p:
                    orig = M.map_line.get(M.map_id[n])
                if not orig or not p.start <= orig <= p.end:
                    orig = p.start
                line = loc[1] + orig - p.start
                d = P.dest[p.gid]
                group = d[1] if d[0] == 'unit' else d[0]
                folder = str(Path(loc[0]).parent)
                rows.append((n, group, folder, loc[0], line, p.file, orig))
        rows.sort()
        with open(self.out / 'index.tsv', 'w') as fh:
            fh.write('declaration\tdestination\tfolder\tfile\tline\toriginal_file\toriginal_line\n')
            for r in rows:
                fh.write('\t'.join(str(x) for x in r) + '\n')
        self.index_rows = len(rows)

    # ------------------------------------------------------------------ project files
    def write_project(self):
        manifest = json.loads((modelmod.PROJECT / 'lake-manifest.json').read_text())
        rev = next(p['rev'] for p in manifest['packages'] if p['name'] == 'mathlib')
        (self.out / 'lakefile.toml').write_text(LAKEFILE.format(rev=rev))
        manifest['name'] = 'RHUnitsCompact'
        (self.out / 'lake-manifest.json').write_text(json.dumps(manifest, indent=1) + '\n')
        shutil.copy(modelmod.PROJECT / 'lean-toolchain', self.out / 'lean-toolchain')
        (self.out / '.gitignore').write_text('.lake/\n')
        (self.out / 'README.md').write_text(README)


README = '''# The compact Lean proof, reorganised by meaning units

Generated by `v2c/tools/reorg` from `grh-lean/grh-compact` and the decomposition of run `v2c/runs/c1`.
Every declaration of the original project appears exactly once, byte for byte; only `import` lines
and scope lines (`section`/`namespace`/`end` and verbatim copies of the original `open`, `variable`,
... commands in effect) are generated.  See `v2c/tools/reorg/REPORT.md`.

- `RHUnits/U0_riemannHypothesis/` — one folder per meaning unit: `paper.md` (placeholder),
  `ThisUnitProof.lean` (the unit's own declarations, verbatim), `DirectSubunits/`,
  `IndirectSubunits/` (units shared by several units below, at their nearest common ancestor).
- `Definitions/`, `Library/`, `Bookkeeping/` — verbatim code, by original file; a file is split
  into parts (`<file>_2.lean`, ...) so that every part is a contiguous run of its original file and
  imports stay acyclic.  Each file imports its whole transitive closure in original order, so Lean
  loads the declarations in their original order.
- `Libraries/` — theorem and definition library (names only for now).
- `unused/` — declarations not reachable from `riemannHypothesis`.
- `index.tsv` — declaration → destination, folder, file, line (and original file, line).
'''
