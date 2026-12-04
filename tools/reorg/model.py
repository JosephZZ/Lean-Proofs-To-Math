"""Load the original Lean project, the map of the compact target and the c1 decomposition.

Everything here is read-only.  The result is a ``Model``:

  files       module name -> SourceFile (path, text, pieces, imports)
  order       module names in a topological order of the original imports
  pieces      all pieces, in global order (module order, then line)
  decl_piece  Lean declaration name -> piece (from the .ilean declaration ranges)
  uses        piece -> set of pieces it uses directly (the map's dependency graph, lifted to pieces)
  map_names   map declaration id -> name;  map_piece: id -> piece
"""
import json
import mmap
import os
import sqlite3
from pathlib import Path

import leanparse

# RH_HOME: installation root holding grh-lean/, the v2c checkout and the output trees (config.env RH_HOME).
RH_HOME = Path(os.environ.get('RH_HOME', '/srv/rh'))
PROJECT = RH_HOME / 'grh-lean/grh-compact'
SRC = PROJECT / 'src'
ILEAN = PROJECT / '.lake/build/lib/lean'
MAP = RH_HOME / 'v2c/data/map-compact'
STORE = RH_HOME / 'v2c/runs/c1/store.sqlite'


class SourceFile:
    def __init__(self, module, path):
        self.module = module
        self.path = path
        self.rel = str(path.relative_to(SRC))
        self.text = path.read_text()
        self.pieces = leanparse.split(self.rel, self.text)
        problem = leanparse.reassemble(self.text, self.pieces)
        if problem:
            raise ValueError(f'{self.rel}: {problem}')
        self.imports = []
        for p in self.pieces:
            if p.kind == 'import':
                for line in p.code.split('\n'):
                    words = line.split()
                    if words[:1] == ['import']:
                        self.imports.extend(words[1:])


def module_of(rel):
    return rel[:-len('.lean')].replace('/', '.')


def ro(path):
    return sqlite3.connect(Path(path).as_uri() + '?mode=ro', uri=True)


class Model:
    def __init__(self):
        self.files = {}
        for path in sorted(SRC.rglob('*.lean')):
            rel = str(path.relative_to(SRC))
            self.files[module_of(rel)] = SourceFile(module_of(rel), path)
        self.order = self._topo()
        self.rank = {m: i for i, m in enumerate(self.order)}
        self.pieces = []
        for m in self.order:
            for p in self.files[m].pieces:
                p.module = m
                p.gid = len(self.pieces)
                self.pieces.append(p)
        self._closure()
        self._decls()
        self._map()

    # ---------------------------------------------------------------- modules
    def _topo(self):
        order, state = [], {}

        def visit(m):
            if state.get(m) == 2:
                return
            if state.get(m) == 1:
                raise ValueError(f'import cycle at {m}')
            state[m] = 1
            for i in sorted(self.files[m].imports):
                if i in self.files:
                    visit(i)
            state[m] = 2
            order.append(m)

        for m in sorted(self.files):
            visit(m)
        return order

    def _closure(self):
        """visible[m]: the project modules m imports transitively (m included)."""
        self.visible = {}
        for m in self.order:
            s = {m}
            for i in self.files[m].imports:
                if i in self.files:
                    s |= self.visible[i]
            self.visible[m] = frozenset(s)

    # ---------------------------------------------------------------- declarations
    def _decls(self):
        """Lean's own declaration ranges (.ilean) decide which piece declares which name."""
        self.decl_piece = {}
        self.decl_line = {}
        self.unplaced_names = []
        for m, f in self.files.items():
            ilean = json.loads((ILEAN / (m.replace('.', '/') + '.ilean')).read_text())
            f.ilean_decls = ilean['decls']
            # Lean's own resolved references: (0-based line, constant name, defining module)
            f.refs = []
            for key, val in ilean.get('references', {}).items():
                try:
                    c = json.loads(key).get('c')
                except ValueError:
                    continue
                if not c or c.get('m') not in self.files:
                    continue
                for u in val.get('usages', ()):
                    f.refs.append((u[0], c['n'], c['m']))
            f.refs.sort()
            starts = [(p.start, p.end, p) for p in f.pieces]
            for name, span in ilean['decls'].items():
                line = span[0] + 1
                hit = [p for s, e, p in starts if s <= line <= e]
                if len(hit) != 1:
                    self.unplaced_names.append((name, m, line))
                    continue
                p = hit[0]
                if name in self.decl_piece and self.rank[self.decl_piece[name].module] < self.rank[m]:
                    continue   # also listed by a later module (`attribute [mk_iff] X`): keep the first
                self.decl_piece[name] = p
                self.decl_line[name] = line
        for p in self.pieces:
            p.names = []
        for name, p in list(self.decl_piece.items()):
            p.names.append(name)
            if p.kind not in ('decl', 'global'):
                raise ValueError(f'{p.file}:{p.start}: {name} declared in a {p.kind} piece')

    def _map(self):
        db = ro(MAP / 'index.sqlite')
        rows = db.execute('SELECT id,name,kind,project,file,line FROM decl').fetchall()
        self.map_name = {r[0]: r[1] for r in rows}
        self.map_id = {r[1]: r[0] for r in rows}
        self.map_kind = {r[0]: r[2] for r in rows}
        self.map_line = {r[0]: r[5] for r in rows}
        self.map_project = {r[0] for r in rows if r[3] == 1}
        self.map_piece = {}
        self.map_problems = []
        by_file = {}
        for f in self.files.values():
            by_file[f.rel] = f
        for i, name, kind, project, file, line in rows:
            p = self.decl_piece.get(name)
            f = by_file.get(file)
            if project != 1 and p is None and not (f is not None and line and line > 0):
                continue  # an external declaration
            if p is None and f is not None:
                hit = [q for q in f.pieces if q.start <= line <= q.end]
                p = hit[0] if len(hit) == 1 else None
            if p is None:
                self.map_problems.append((name, file, line))
                continue
            if f is None or p.file != file:
                # Lean's .ilean range wins (the map indexes `attribute [mk_iff] X` as X's line)
                self.map_problems.append((name, file, line, 'file mismatch', p.file))
                if f is not None:
                    hit = [q for q in f.pieces if q.start <= line <= q.end and q.kind == 'decl']
                    if len(hit) == 1:
                        p = hit[0]
            self.map_piece[i] = p
        with (MAP / 'uses.bin').open('rb') as stream:
            data = stream.read()
        words = memoryview(data).cast('I')
        size, edges = words[0], words[1]
        cut = 3 + size
        offsets = words[2:cut]
        targets = words[cut:cut + edges]
        self.map_uses = {}
        for i in self.map_piece:
            self.map_uses[i] = list(targets[offsets[i]:offsets[i + 1]])
        db.close()
