"""Unit folder tree and the split of destinations into files with an acyclic import graph.

Unit folders (METHOD.md 4.3): a unit used by one unit goes into that unit's DirectSubunits/; a unit
used by several goes into the DirectSubunits/ of the one among them that is an ancestor (in the unit
graph) of all the others, if there is one, else into the IndirectSubunits/ of the users' nearest
common ancestor in the folder tree.

Files: every unit has exactly one file (ThisUnitProof.lean).  The other destinations
(Definitions/<orig>, Library/<orig>, Bookkeeping/<orig>, unused/<orig>) are filled greedily in the
original global order; a piece joins the current file of its destination unless one of its
dependencies lives in a file that (transitively) imports that file, in which case the destination
gets a new file (<orig>_2, <orig>_3, ...).  Since pieces are processed in an order in which every
dependency comes first, the import graph stays acyclic; unit files are fixed, so a cycle through a
unit file is detected and reported.
"""
import re
from collections import defaultdict

CAT_DIR = {'Definitions': 'Definitions', 'Library': 'Library', 'Bookkeeping': 'Bookkeeping',
           'unused': 'unused'}


def safe_component(s):
    s = re.sub(r'[\s/\\«»:*?"<>|]', '_', s)
    return s


def module_component(c):
    """Escape a path component for an `import` line."""
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_']*", c):
        return c
    return f'«{c}»'


def module_name(path):
    """RHUnits/U0_x/ThisUnitProof.lean -> RHUnits.U0_x.ThisUnitProof (escaped)"""
    parts = path[:-len('.lean')].split('/')
    return '.'.join(module_component(c) for c in parts)


class UnitTree:
    def __init__(self, store, report):
        S = store
        self.units = S.units
        edges = {(a, b) for a, b in S.edges if a in S.units and b in S.units}
        self.children = defaultdict(set)
        self.users = defaultdict(set)
        for a, b in edges:
            self.children[a].add(b)
            self.users[b].add(a)
        roots = [u for u in S.units if not self.users[u]]
        if roots != ['U0']:
            report['unit_roots'].append(f'roots of the unit graph: {roots}')
        # descendants in the unit graph
        self.desc = {}

        def descendants(u, stack=()):
            if u in self.desc:
                return self.desc[u]
            if u in stack:
                report['unit_cycle'].append(' -> '.join(stack + (u,)))
                return set()
            out = set()
            for c in self.children[u]:
                out |= {c} | descendants(c, stack + (u,))
            self.desc[u] = out
            return out
        for u in S.units:
            descendants(u)
        # topological order (users before used)
        order, seen = [], set()

        def visit(u):
            if u in seen:
                return
            seen.add(u)
            for c in sorted(self.children[u], key=unit_key):
                visit(c)
            order.append(u)
        for r in sorted(roots, key=unit_key):
            visit(r)
        order.reverse()
        self.folder_parent = {}   # unit -> (parent unit, 'DirectSubunits'|'IndirectSubunits')
        for u in order:
            us = self.users[u]
            if not us:
                continue
            if len(us) == 1:
                self.folder_parent[u] = (next(iter(us)), 'DirectSubunits')
                continue
            tops = [a for a in us if all(b == a or b in self.desc[a] for b in us)]
            if tops:
                self.folder_parent[u] = (tops[0], 'DirectSubunits')
                continue
            chains = [self.folder_chain(a) for a in us]
            common = None
            for level in zip(*chains):
                if all(x == level[0] for x in level):
                    common = level[0]
                else:
                    break
            self.folder_parent[u] = (common, 'IndirectSubunits')
        self.paths = {}
        for u in order:
            self.paths[u] = self._path(u)

    def folder_chain(self, u):
        chain = [u]
        while chain[-1] in self.folder_parent:
            chain.append(self.folder_parent[chain[-1]][0])
        return list(reversed(chain))

    def folder_name(self, u):
        theorems = self.units[u]['record'].get('theorems') or [u]
        return safe_component(f'{u}_{theorems[0].rsplit(".", 1)[-1]}')

    def _path(self, u):
        if u not in self.folder_parent:
            return f'RHUnits/{self.folder_name(u)}'
        parent, kind = self.folder_parent[u]
        return f'{self.paths[parent]}/{kind}/{self.folder_name(u)}'

    def file(self, u):
        return self.paths[u] + '/ThisUnitProof.lean'

    def folder_children(self, u):
        return sorted((c for c, (p, _) in self.folder_parent.items() if p == u), key=unit_key)


def unit_key(u):
    return [int(x) if x.isdigit() else x for x in re.split(r'[.]', u[1:])]


class Bits:
    """Reachability in a growing DAG of files, kept as bit sets."""

    def __init__(self):
        self.reach = []   # files reachable from i (excluding i)
        self.anc = []     # files that reach i
        self.edges = []

    def add_node(self):
        self.reach.append(0)
        self.anc.append(0)
        self.edges.append(set())
        return len(self.reach) - 1

    def reaches(self, a, b):
        return a == b or bool(self.reach[a] >> b & 1)

    def add_edge(self, a, b):
        if a == b or b in self.edges[a]:
            return True
        if self.reaches(b, a):
            return False
        self.edges[a].add(b)
        down = self.reach[b] | (1 << b)
        up = self.anc[a] | (1 << a)
        x = up
        while x:
            low = x & -x
            i = low.bit_length() - 1
            self.reach[i] |= down
            x ^= low
        y = down
        while y:
            low = y & -y
            i = low.bit_length() - 1
            self.anc[i] |= up
            y ^= low
        return True


class Layout:
    def __init__(self, M, P, tree, report):
        self.M, self.P, self.tree, self.report = M, P, tree, report
        self.files = []          # file index -> relative path
        self.content = defaultdict(list)   # file index -> pieces (in global order)
        self.seg_of = {}         # piece gid -> file index
        self.G = Bits()
        self.unit_file = {}
        for u in tree.paths:
            self.unit_file[u] = self._new_file(tree.file(u))
        self.current = {}        # flexible destination -> file index
        self.open_deps = []
        self.sealed = set()
        self.last_flex = {}      # original module -> destination of its last placed piece
        self.group_file = {}     # group root -> its file
        self.needed_by = defaultdict(set)   # file -> groups whose members need pieces in it
        self.count = defaultdict(int)
        self._assign()
        self._unit_children()
        self._private_check()

    def _new_file(self, path):
        i = self.G.add_node()
        self.files.append(path)
        return i

    def _flex_path(self, dest, n):
        cat, orig = dest
        base = orig[:-len('.lean')]
        return f'{CAT_DIR[cat]}/{base}{"" if n == 1 else f"_{n}"}.lean'

    def deps(self, p):
        out = set()
        for q in self.P.deps(p):
            if q.gid in self.P.dest and q is not p:
                out.add(q)
        # `open X` for a project namespace X: the file must import some declaration in X
        rank = {'Definitions': 0, 'Library': 0, 'Bookkeeping': 0, 'unit': 1, 'unused': 2}
        here = self.P.dest.get(p.gid)
        for o, cands in getattr(p, 'open_needs', ()):
            cands = [q for q in cands if q.gid in self.seg_of or q is p]
            if not cands or any(q is p or q in out for q in cands):
                continue
            if here is not None and here[0] != 'unused':
                cands = [q for q in cands if self.P.dest[q.gid][0] != 'unused'] or cands
            if here is not None and here[0] in ('Definitions', 'Library', 'Bookkeeping'):
                cands = [q for q in cands if self.P.dest[q.gid][0] != 'unit'] or cands
            best = min(cands, key=lambda q: (rank[self.P.dest[q.gid][0]], q.gid))
            out.add(best)
            self.open_deps.append((p, o, best))
        return out

    def _assign(self):
        M, P = self.M, self.P
        anchored = defaultdict(list)
        for p in M.pieces:
            if p.kind == 'comment' and getattr(p, 'anchor', None) is not None:
                anchored[p.anchor.gid].append(p)
        for p in M.pieces:
            if p.gid not in P.dest:
                continue
            if p.kind == 'comment' and getattr(p, 'anchor', None) is not None:
                continue   # placed together with its anchor
            d = P.dest[p.gid]
            deps = self.deps(p)
            missing = [q for q in deps if q.gid not in self.seg_of]
            for q in missing:
                self.report['dependency_not_yet_placed'].append(
                    f'{p.file}:{p.start} {p.names[:1]} -> {q.file}:{q.start} {q.names[:1]}')
            deps = [q for q in deps if q.gid in self.seg_of]
            if d[0] == 'unit':
                f = self.unit_file[d[1]]
                for q in deps:
                    if not self.G.add_edge(f, self.seg_of[q.gid]):
                        self.report['import_cycle'].append(
                            f'{self.files[f]} needs {self.files[self.seg_of[q.gid]]} '
                            f'({p.names[:1]} uses {q.names[:1]}), which imports it')
            elif p.gid in P.group_of:
                # a declaration with a local attribute and the pieces using it in its scope: a file
                # of their own (only they are in it, so no cycle can pass through it)
                root = P.group_of[p.gid]
                if root == p.gid:
                    self.count[d] += 1
                    f = self._new_file(self._flex_path(d, self.count[d]))
                else:
                    f = self.seg_of[root]
                for q in deps:
                    if not self.G.add_edge(f, self.seg_of[q.gid]):
                        self.report['colocation_cycle'].append(
                            f'{p.names[:1]} must stay with {M.pieces[P.group_of[p.gid]].names[:1]} '
                            f'but needs {self.files[self.seg_of[q.gid]]}')
            else:
                f = self.current.get(d)
                # files are contiguous runs of their original file: a piece of another destination
                # in between closes the run (keeps the original declaration order when loading)
                if self.last_flex.get(p.module) not in (None, d):
                    f = None
                if f is None or f in self.sealed or \
                        any(self.G.reaches(self.seg_of[q.gid], f) and self.seg_of[q.gid] != f
                            for q in deps) or self._group_conflict(p, f, deps):
                    self.count[d] += 1
                    f = self._new_file(self._flex_path(d, self.count[d]))
                    self.current[d] = f
                for q in deps:
                    ok = self.G.add_edge(f, self.seg_of[q.gid])
                    assert ok, (p, q)
            self.seg_of[p.gid] = f
            self.content[f].append(p)
            self.last_flex[p.module] = d if d[0] != 'unit' else ('unit', None)
            # a file imported by another one takes no later pieces: every file then sees only what
            # preceded it in the original (no extra simp lemmas, instances, ...)
            for q in deps:
                if self.seg_of[q.gid] != f:
                    self.sealed.add(self.seg_of[q.gid])
            if p.gid in P.group_of and P.group_of[p.gid] == p.gid:
                self.group_file[p.gid] = f
            self.needed_by[f] |= P.group_needed.get(p.gid, set())
            for c in anchored.get(p.gid, ()):
                self.seg_of[c.gid] = f
                self.content[f].append(c)
        for f in self.content:
            self.content[f].sort(key=lambda x: x.gid)
        unplaced = [p for p in M.pieces if p.gid in P.dest and p.gid not in self.seg_of]
        for p in unplaced:
            self.report['piece_without_file'].append(f'{p.file}:{p.start}')

    def _group_conflict(self, p, f, deps):
        """Would putting p into file f let a local-attribute group's file import itself?"""
        P = self.P
        roots = set(self.needed_by[f]) | P.group_needed.get(p.gid, set())
        for r in roots:
            g = self.group_file.get(r)
            if g is None:
                continue
            if self.G.reaches(f, g) and r in P.group_needed.get(p.gid, set()):
                return True
            if r in self.needed_by[f] and any(self.G.reaches(self.seg_of[q.gid], g) for q in deps):
                return True
        return False

    def _private_check(self):
        """A private declaration is only visible in its own file: its users must be there too."""
        P, M = self.P, self.M
        for p in M.pieces:
            if not any(n.startswith('_private.') for n in getattr(p, 'names', ())):
                continue
            users = [q for q in M.pieces if q.gid in self.seg_of and p in (q.term | q.tref)]
            bad = [q for q in users if self.seg_of[q.gid] != self.seg_of[p.gid]]
            msg = (f'private {p.names[0].rsplit(".", 1)[-1]} ({p.file}:{p.start}) in '
                   f'{self.files[self.seg_of[p.gid]]}; users: '
                   + ', '.join(f'{q.names[:1]} in {self.files[self.seg_of[q.gid]]}' for q in users))
            self.report['private_ok' if not bad else 'private_separated_from_users'].append(msg)

    def _unit_children(self):
        """A unit file also imports the files of its folder children (when that is acyclic)."""
        for u, f in self.unit_file.items():
            for c in self.tree.folder_children(u):
                if not self.G.add_edge(f, self.unit_file[c]):
                    self.report['child_import_skipped'].append(
                        f'{u} cannot import its folder child {c} (cycle)')

    def imports(self, f):
        """Imports in the original order of their contents: Lean prefers, among instances and simp
        lemmas of equal priority, the later declared one, and declaration order across modules
        follows import order."""
        def first(i):
            c = self.content.get(i)
            return (c[0].gid if c else 10 ** 9, self.files[i])
        # the whole transitive closure, in original order: Lean then loads the declarations in
        # the order they had in the original project
        closure = []
        x = self.G.reach[f]
        while x:
            low = x & -x
            closure.append(low.bit_length() - 1)
            x ^= low
        return sorted(closure, key=first)
