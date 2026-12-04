"""Decide where every piece of the original project goes.

Destinations
  ('unit', U)              RHUnits/.../U_<name>/ThisUnitProof.lean
  ('Definitions', file)    Definitions/<original path>
  ('Library', file)        Library/<original path>
  ('Bookkeeping', file)    Bookkeeping/<original path>
  ('unused', file)         unused/<original path>
(the bottom-layer and unused destinations may be split into several files to avoid import cycles;
see layout.py).

Rules (METHOD.md 4.1 and 4.3):
  * a unit's Lean theorem(s) (record.theorems) go to the unit; so do the declarations its coverage
    table marks `shell` (absorbed into the unit's proof), when only that unit absorbs them;
  * coverage destinations theorem_library / definition_library / bookkeeping send a declaration to
    Library / Definitions / Bookkeeping (conflicts: the global library_names entry, else the lowest
    of Definitions < Library < Bookkeeping);
  * other reachable definitions (def, structure, class, inductive, instance) go to Definitions;
  * other reachable theorems follow the pieces that use them: the lowest bottom destination among
    their users; if all users are in one unit, that unit; if they are in several units, Library
    (reported: METHOD says this case should not occur);
  * pieces not reachable from the top theorem go to unused/;
  * comments travel with the next declaration of their file (the previous one at the end of a file);
  * global attribute commands go with their (latest) project target, or to Definitions when all
    targets are external;
  * the bottom layer may not use a unit's declarations: a non-theorem unit piece used from the
    bottom is moved down (to Library/Definitions) and reported; a unit theorem used from the bottom
    is reported as unplaceable.
"""
import json
import re
from collections import defaultdict, Counter
from pathlib import Path

import context
import model as modelmod

BOTTOM = ('Definitions', 'Library', 'Bookkeeping')
LIB_OF_ROW = {'theorem_library': 'Library', 'definition_library': 'Definitions',
              'bookkeeping': 'Bookkeeping'}
LIB_OF_NAME = {'theorems': 'Library', 'definitions': 'Definitions', 'bookkeeping': 'Bookkeeping'}
AUX = re.compile(r'(^|\.)(_|match_\d|proof_\d|eq_\d|eq_def$|brecOn|below$|casesOn$|recOn$|rec$|'
                 r'noConfusion|ibelow|binductionOn|sizeOf_spec|injEq|inj$|mk\.)')
HERE = Path(__file__).resolve().parent
NAMESPACES = HERE / 'data' / 'mathlib_namespaces.txt'
TOP = 'riemannHypothesis'
FULL_ENV = HERE / 'data' / 'full_env.tsv'
COLOCATE = HERE / 'data' / 'colocate.tsv'


class Store:
    def __init__(self, path=modelmod.STORE):
        db = modelmod.ro(path)
        self.units = {}
        for uid, parent, status, record in db.execute('SELECT id,parent,status,record FROM units'):
            self.units[uid] = dict(id=uid, parent=parent, status=status, record=json.loads(record))
        self.edges = set(db.execute('SELECT source,target FROM edges').fetchall())
        for u in self.units.values():
            if u['parent']:
                self.edges.add((u['parent'], u['id']))
        self.library_names = dict(db.execute('SELECT name,library FROM library_names').fetchall())
        self.unit_names = dict(db.execute('SELECT name,unit FROM unit_names').fetchall())
        db.close()


class Placement:
    def __init__(self, M, store, log=print):
        self.M, self.S, self.log = M, store, log
        self.report = defaultdict(list)
        scope_problems = context.track(M)
        if scope_problems:
            raise ValueError('scope tracking: ' + '; '.join(scope_problems[:5]))
        M.map_ids_of = defaultdict(list)
        for i, p in M.map_piece.items():
            M.map_ids_of[p.gid].append(i)
        self._names()
        self._deps()
        self._classify()

    # ------------------------------------------------------------------ names & dependencies
    def _names(self):
        M = self.M
        names = dict(M.decl_piece)
        for i, p in M.map_piece.items():
            names.setdefault(M.map_name[i], p)
        # `export NS (a b)` creates aliases <current namespace>.a
        for p in M.pieces:
            if p.kind == 'global' and p.words[0] == 'export':
                for sel in re.findall(r'\(([^)]*)\)', p.code):
                    for a in sel.split():
                        names.setdefault((p.namespace + '.' if p.namespace else '') + a, p)
        self.names = names

    def piece_of(self, name):
        """The piece declaring ``name``; auxiliary names fall back to their main declaration."""
        k = name
        while True:
            p = self.names.get(k)
            if p is not None:
                return p
            if '.' not in k:
                return None
            k = k.rsplit('.', 1)[0]

    def _deps(self):
        M = self.M
        for p in M.pieces:
            p.term = set()
            p.tref = set()
            p.ctx = set()
            p.dependents_extra = set()
        # term-level dependencies (the map's graph, lifted to pieces)
        for i, p in M.map_piece.items():
            for j in M.map_uses.get(i, ()):
                q = M.map_piece.get(j)
                if q is not None and q is not p:
                    p.term.add(q)
        R = context.Resolver(M, self.names)
        for p in M.pieces:
            bad = [q for q in p.term if not R.visible(p, q)]
            for q in bad:
                # the map folds some generated declarations into the wrong source declaration
                self.report['invisible_term_dep_dropped'].append(
                    f'{p.file}:{p.start} {p.names[:1]} -> {q.file}:{q.start} {q.names[:1]}')
                p.term.discard(q)
        # textual references: Lean's own (.ilean), plus `export` aliases (which Lean resolves to
        # their targets, but the alias must still be in scope)
        self.resolver = R
        import bisect
        exports = {n: q for n, q in self.names.items() if q.kind == 'global' and q.words[0] == 'export'}
        RX = context.Resolver(M, exports) if exports else None
        for f in M.files.values():
            lines = [r[0] for r in f.refs]
            for p in f.pieces:
                if p.kind in ('import', 'comment'):
                    continue
                a = bisect.bisect_left(lines, p.start - 1)
                b = bisect.bisect_right(lines, p.end - 1)
                for _, n, mod in f.refs[a:b]:
                    q = M.decl_piece.get(n)
                    if q is None or q.module != mod:
                        q = self.piece_of(n)
                    if q is not None and q is not p and R.visible(p, q):
                        p.tref.add(q)
                if RX is not None:
                    for n, q in RX.resolve(p).items():
                        if q is not p:
                            p.tref.add(q)
        # namespaces opened by context commands must exist where the piece lands
        mathlib_ns = set(NAMESPACES.read_text().split()) if NAMESPACES.exists() else None
        if mathlib_ns is None:
            raise FileNotFoundError(f'{NAMESPACES} missing: run `reorg.py namespaces` first')
        ns_first = {}
        ns_strict = {}
        for p in M.pieces:
            names = set(getattr(p, 'names', ())) | {M.map_name[i] for i in M.map_ids_of.get(p.gid, ())}
            for n in names:
                parts = n.split('.')
                # a structure/class/inductive X also registers the namespace X (a def/abbrev X
                # does not: such candidates are only used when nothing better exists)
                for k in range(1, len(parts) + 1):
                    key = '.'.join(parts[:k])
                    lst = ns_first.setdefault(key, [])
                    if not lst or lst[-1] is not p:
                        lst.append(p)
                    if k < len(parts):
                        ns_strict.setdefault(key, set()).add(p.gid)
        self.ns_pieces = ns_first
        # scoped attributes: `scoped[NS] attribute [...] x`, or `attribute [scoped ...] x` in NS
        self.scoped = defaultdict(list)
        for p in M.pieces:
            if p.kind != 'global':
                continue
            m = re.match(r'\s*scoped\s*\[([^\]]*)\]', p.code)
            if m:
                self.scoped[m.group(1).strip()].append(p)
                ns_first.setdefault(m.group(1).strip(), []).append(p)
            elif re.match(r'\s*attribute\s*\[\s*scoped\b', p.code) and p.namespace:
                self.scoped[p.namespace].append(p)
        self.mathlib_ns = mathlib_ns

        def ns_dep(piece, opened):
            if opened in mathlib_ns:
                return None
            cands = [q for q in ns_first.get(opened, ()) if R.visible(piece, q) or q is piece]
            return cands
        self.ns_dep = ns_dep
        self._global_effects()
        # context commands in scope: their textual references, and the namespaces they open
        for p in M.pieces:
            if p.kind in ('import', 'context'):
                continue
            for opener, cmds in p.scope:
                for c in cmds:
                    p.ctx |= c.tref
            p.open_needs = []
            seen_opens = []
            for o in p.opens:
                variants = context.open_variants(o, p.namespace, seen_opens)
                seen_opens.append(o)
                for v in variants:   # opening NS activates its scoped attributes
                    p.ctx |= {q for q in self.scoped.get(v, ()) if R.visible(p, q)}
                if any(v in mathlib_ns for v in variants):
                    continue
                cands = []
                for v in variants:
                    cands += [q for q in ns_first.get(v, ()) if R.visible(p, q)]
                strict = [q for q in cands if any(q.gid in ns_strict.get(v, ()) for v in variants)]
                cands = strict or cands
                if not cands:
                    if not any(v in ns_first for v in variants):
                        self.report['open_unknown'].append(f'{p.file}: open {o}')
                    continue
                p.open_needs.append((o, cands))

    def _global_effects(self):
        """Global commands without declarations of their own (attribute [simp] x, export, ...)."""
        M = self.M
        words = {}

        def wordset(q):
            if q.gid not in words:
                words[q.gid] = set(re.findall(r"[^\W\d][\w'₀-₉!?]*", q.code))
            return words[q.gid]
        for p in M.pieces:
            if p.kind != 'global' or p.names:
                continue
            targets = [q for q in p.tref if q.kind == 'decl']
            if p.words[0] == 'export':
                # export NS (a b): the targets are NS.a, NS.b (NS possibly relative)
                m = re.match(r'\s*export\s+(\S+)\s*\(([^)]*)\)', p.code)
                if m:
                    ns = p.namespace.split('.') if p.namespace else []
                    for a in m.group(2).split():
                        for pre in ['.'.join(ns[:i]) for i in range(len(ns), -1, -1)]:
                            full = (pre + '.' if pre else '') + m.group(1) + '.' + a
                            q = self.names.get(full)
                            if q is not None and q is not p:
                                targets.append(q)
                                p.tref.add(q)
                                break
            p.attr_targets = targets
            later = [q for q in M.pieces[p.gid + 1:] if q.kind in ('decl', 'global') and
                     (q.module == p.module or p.module in M.visible[q.module])]
            if targets:
                p.term |= set(targets)
                tg = set(targets)
                attrs = p.code.split(']', 1)[0]
                pats = []
                if re.search(r'\bsimp', attrs):
                    pats.append(self.SIMP_TACTICS)
                if 'grind' in attrs:
                    pats.append(re.compile(r'\bgrind\b'))
                if 'fun_prop' in attrs:
                    pats.append(re.compile(r'\b(fun_prop|continuity|measurability)\b'))
                if 'instance' in attrs or 'reducible' in attrs:
                    pats.append(re.compile(''))
                for q in later:
                    if (q.term | q.tref) & tg or (q.module == p.module and
                                                  any(pt.search(q.code) for pt in pats)):
                        q.dependents_extra.add(p)
            elif re.match(r'\s*attribute\b', p.code):
                # an attribute on external declarations (instance priorities, simp sets, ...)
                # acts on everything after it
                for q in later:
                    q.dependents_extra.add(p)
            else:
                # export / scoped attribute on external declarations: what mentions them
                acted = re.sub(r'^[^\]]*\]', ' ', p.code.split('\n', 1)[0] + ' ' + p.code.split('\n', 1)[-1])
                short = {w.rsplit('.', 1)[-1] for w in re.findall(r"[^\s\[\],()]+", acted)}
                short -= {'attribute', 'export', 'for', 'in', 'deriving', 'instance'}
                for q in later:
                    if short & wordset(q):
                        q.dependents_extra.add(p)

        # coercion instances are unfolded during elaboration and never appear in proof terms:
        # every later piece that can see one may rely on it
        coe = re.compile(r':\s*(CoeFun|CoeSort|Coe|CoeTC|CoeOut|CoeHead|CoeTail|CoeDep|CoeHTCT|'
                         r'CoeOTC|CoeT)\b')
        self.coe_instances = []
        for p in M.pieces:
            m = re.search(r'\binstance\b', p.code) if p.kind == 'decl' else None
            header = p.code[m.end():].split(':=', 1)[0].split(' where', 1)[0] if m else ''
            # the class is what follows the last top-level `:` of the header
            depth, last = 0, -1
            for k, ch in enumerate(header):
                if ch in '([{⦃':
                    depth += 1
                elif ch in ')]}⦄':
                    depth -= 1
                elif ch == ':' and depth == 0:
                    last = k
            if m and last >= 0 and coe.match(header[last:]):
                self.coe_instances.append(p)
                for q in M.pieces[p.gid + 1:]:
                    if q.kind in ('decl', 'global') and \
                            (q.module == p.module or p.module in M.visible[q.module]):
                        q.dependents_extra.add(p)

        # `@[simp]` lemmas proved by `rfl` and `@[simps]` projections are used by simp/dsimp
        # without a trace in the proof term: later pieces of the same file that run simp-like
        # tactics, and later pieces elsewhere that also mention the lemma's namespace, may use them
        rfl_proof = re.compile(r':=\s*(\(\s*)?(by\s+rfl|rfl|Iff\.rfl|by\s+simp\b[^\n]*|by\s+dsimp\b[^\n]*|by\s+ext\s*;\s*rfl)\s*\)?\s*$')
        self.rfl_simp = []
        for p in M.pieces:
            if p.kind != 'decl':
                continue
            m = self.LOCAL_KW.search(p.code)
            head = p.code[:m.start()] if m else ''
            attrs = ' '.join(re.findall(r'@\[([^\]]*)\]', head))
            if re.search(r'\blocal\b', head):
                continue
            simps = re.search(r'\bsimps\b', attrs)
            rfl_simp = re.search(r'(^|[\s,])simp\b', attrs) and rfl_proof.search(p.code.rstrip())
            if not (simps or rfl_simp):
                continue
            self.rfl_simp.append(p)
            ns = {n.rsplit('.', 1)[0].rsplit('.', 1)[-1] for n in p.names if '.' in n}
            ns_re = re.compile(r'\b(' + '|'.join(map(re.escape, ns)) + r')\b') if ns else None
            for q in M.pieces[p.gid + 1:]:
                if q.kind != 'decl':
                    continue
                if q.module == p.module:
                    if self.SIMP_TACTICS.search(q.code):
                        q.dependents_extra.add(p)
                elif p.module in M.visible[q.module] and ns_re is not None and \
                        self.SIMP_TACTICS.search(q.code) and ns_re.search(q.code):
                    q.dependents_extra.add(p)
        # `variable` binders are elaborated with the instances declared before them in their file
        inst = re.compile(r'(^|\s)instance\b')
        for f in M.files.values():
            seen = []
            for c in f.pieces:
                if c.kind == 'decl':
                    m = self.LOCAL_KW.search(c.code)
                    if m and m.group(1) == 'instance' and not re.search(r'\blocal\b', c.code[:m.start()]):
                        seen.append(c)
                elif c.kind == 'context' and c.words[0] == 'variable':
                    c.tref |= set(seen)
        # declarations the map does not know (no proof-term edges): every later visible piece
        # that mentions their last name component (also as `x.name`) may use them
        mapped = set(M.map_id)
        self.unmapped = []
        for n, p in M.decl_piece.items():
            if n in mapped:   # .ilean only lists declarations written in the source
                continue
            self.unmapped.append(n)
            word = re.compile(r'(?<![\w\'])' + re.escape(n.rsplit('.', 1)[-1]) + r'(?![\w\'])')
            for q in M.pieces[p.gid + 1:]:
                if q.kind in ('decl', 'global') and \
                        (q.module == p.module or p.module in M.visible[q.module]) and word.search(q.code):
                    q.dependents_extra.add(p)

        # declarations whose tactics need the whole attribute environment they originally saw
        # (data/full_env.tsv, filled by `reorg.py repair` from build errors)
        self.full_env = []
        listed = set()
        if FULL_ENV.exists():
            for line in FULL_ENV.read_text().splitlines():
                if line.strip() and not line.startswith('#'):
                    listed.add(tuple(line.split('\t')[:2]))
        self.full_env_listed = listed


    def deps(self, p):
        return p.term | p.tref | p.ctx | p.dependents_extra

    # ------------------------------------------------------------------ classification
    def main_names(self, p):
        names = set(p.names) | {self.M.map_name[i] for i in self.M.map_ids_of.get(p.gid, ())}
        return {n for n in names if not any(n.startswith(m + '.') for m in names)}

    def _kind(self, p):
        kinds = {self.M.map_kind[i] for i in self.M.map_ids_of.get(p.gid, ())}
        if kinds & {'def', 'ind', 'ctor'}:
            return 'def'
        if 'thm' in kinds:
            return 'thm'
        words = [w for w in p.words if w not in ('@', 'private', 'protected', 'noncomputable')]
        for w in re.findall(r"\b(theorem|lemma|def|abbrev|instance|structure|class|inductive|alias|"
                            r"opaque|axiom|example|deriving|irreducible_def)\b", p.code):
            return 'thm' if w in ('theorem', 'lemma', 'alias', 'example') else 'def'
        return 'def'

    def _classify(self):
        M, S = self.M, self.S
        dest = {}
        self.unit_theorem_piece = {}
        claims_shell = defaultdict(set)
        claims_lib = defaultdict(set)
        rows_seen = Counter()
        for uid, u in S.units.items():
            for t in u['record'].get('theorems') or []:
                p = self.piece_of(t)
                if p is None:
                    self.report['missing_unit_theorem'].append(f'{uid}: {t}')
                    continue
                if p.gid in dest and dest[p.gid] != ('unit', uid):
                    self.report['piece_in_two_units'].append(f'{t}: {dest[p.gid][1]} and {uid}')
                    continue
                dest[p.gid] = ('unit', uid)
                self.unit_theorem_piece[uid] = self.unit_theorem_piece.get(uid, []) + [p]
            for r in u['record'].get('rows') or []:
                d = r['destination']
                rows_seen[d] += 1
                if d in ('mathlib', 'child_unit', 'existing_unit'):
                    continue
                if AUX.search(r['name']) or r['name'] not in self.names:
                    continue  # auxiliary names stay with their main declaration
                p = self.names[r['name']]
                if d == 'shell':
                    claims_shell[p.gid].add(uid)
                elif d in LIB_OF_ROW:
                    claims_lib[p.gid].add((LIB_OF_ROW[d], r['name']))
        self.rows_seen = rows_seen
        order = {'Definitions': 0, 'Library': 1, 'Bookkeeping': 2}
        for gid in set(claims_shell) | set(claims_lib):
            if gid in dest:
                if claims_lib.get(gid):
                    self.report['unit_theorem_also_library'].append(
                        f'{M.pieces[gid].names[:1]} ({dest[gid][1]}) also cited as '
                        f'{sorted(c for c, _ in claims_lib[gid])}')
                continue
            p = M.pieces[gid]
            shell = claims_shell.get(gid, set())
            libs = claims_lib.get(gid, set())
            if len(shell) == 1 and not libs:
                dest[gid] = ('unit', next(iter(shell)))
                continue
            if libs:
                # claims on the piece's main names (not on structure fields etc.) decide
                mains = self.main_names(p)
                main_libs = {(c, n) for c, n in libs if n in mains} or libs
                cats = {c for c, _ in main_libs}
                glob = {LIB_OF_NAME.get(S.library_names.get(n)) for _, n in main_libs} - {None}
                pick = sorted(glob or cats, key=order.get)[0]
                if len(cats) > 1:
                    self.report['library_conflict'].append(
                        f'{p.file}:{p.start} {sorted(n for _, n in main_libs)[:3]}: '
                        f'{sorted(cats)} -> {pick}')
            else:
                pick = 'Definitions' if self._kind(p) == 'def' else 'Library'
            if shell:
                self.report['shell_shared'].append(
                    f'{p.names[:1] or p.file}: shell in {sorted(shell)}'
                    + (f', library {sorted(c for c, _ in libs)}' if libs else '') + f' -> {pick}')
            dest[gid] = (pick, p.file)
        self.dest = dest
        self._reach()
        self._follow()
        self._globals_and_comments()
        self._bottom_check()
        self._full_env()
        self._colocate()
        self._after_colocate_check()

    def _reach(self):
        M = self.M
        top = self.piece_of(TOP)
        seen = {top.gid}
        stack = [top]
        while stack:
            p = stack.pop()
            for q in self.deps(p):
                if q.gid not in seen:
                    seen.add(q.gid)
                    stack.append(q)
        self.reachable = seen
        # reachable through text/context references only
        seen_term = {top.gid}
        stack = [top]
        while stack:
            p = stack.pop()
            for q in p.term:
                if q.gid not in seen_term:
                    seen_term.add(q.gid)
                    stack.append(q)
        self.reachable_term = seen_term
        for uid, ps in self.unit_theorem_piece.items():
            for p in ps:
                if p.gid not in seen:
                    self.report['unit_theorem_unreachable'].append(f'{uid}: {p.names[:1]}')

    def _follow(self):
        """Destinations of the remaining reachable pieces."""
        M = self.M
        dest = self.dest
        users = defaultdict(set)
        for p in M.pieces:
            if p.gid in self.reachable and not (p.kind == 'global' and not p.names):
                for q in self.deps(p):
                    users[q.gid].add(p.gid)
        self.users = users
        todo = [p for p in M.pieces if p.gid in self.reachable and p.gid not in dest
                and (p.kind == 'decl' or (p.kind == 'global' and p.names))]
        for p in todo:
            if self._kind(p) == 'def':
                dest[p.gid] = ('Definitions', p.file)
        # theorems: users come later in the global order, so go backwards
        order = {'Definitions': 0, 'Library': 1, 'Bookkeeping': 2}
        for p in sorted(todo, key=lambda x: -x.gid):
            if p.gid in dest:
                continue
            ds = [dest.get(g) for g in users[p.gid]]
            ds = [d for d in ds if d is not None]
            bottoms = sorted({d[0] for d in ds if d[0] in order}, key=order.get)
            units = sorted({d[1] for d in ds if d[0] == 'unit'})
            if bottoms:
                dest[p.gid] = (bottoms[0], p.file)
            elif len(units) == 1:
                dest[p.gid] = ('unit', units[0])
            elif units:
                dest[p.gid] = ('Library', p.file)
                self.report['theorem_shared_by_units'].append(
                    f'{p.names[:1] or p.file}: used by units {units} -> Library')
            else:
                dest[p.gid] = ('Library', p.file)
                self.report['reachable_only_via_attribute_command'].append(f'{p.names[:1] or p.file}')
        for p in M.pieces:
            if (p.kind == 'decl' or (p.kind == 'global' and p.names)) and p.gid not in dest:
                dest[p.gid] = ('unused', p.file)

    def _globals_and_comments(self):
        M = self.M
        dest = self.dest
        for p in M.pieces:
            if p.kind != 'global' or p.gid in dest:
                continue
            targets = getattr(p, 'attr_targets', None)
            if targets:
                t = max(targets, key=lambda q: q.gid)
                dest[p.gid] = dest.get(t.gid) or ('unused', p.file)
            else:
                dest[p.gid] = ('Definitions' if p.gid in self.reachable else 'unused', p.file)
        for f in M.files.values():
            ps = f.pieces
            for k, p in enumerate(ps):
                if p.kind != 'comment':
                    continue
                nxt = next((q for q in ps[k + 1:] if q.kind in ('decl', 'global')), None)
                if nxt is None:
                    nxt = next((q for q in reversed(ps[:k]) if q.kind in ('decl', 'global')), None)
                p.anchor = nxt
                if nxt is not None:
                    dest[p.gid] = dest[nxt.gid]
                else:
                    dest[p.gid] = ('unused', p.file)
                    self.report['comment_without_declaration'].append(f'{p.file}:{p.start}')

    def _bottom_check(self):
        """A piece may only use unit pieces it can import.

        The bottom layer may not use a unit's pieces, and a unit may only use the non-theorem pieces
        (shell, auxiliary) of its own descendants.  A non-theorem unit piece used from elsewhere is
        moved down (Definitions/Library) and reported; a unit theorem used from the bottom layer is
        reported (it stays in its unit; the import graph decides whether that is buildable).
        """
        M = self.M
        dest = self.dest
        theorem_pieces = {p.gid for ps in self.unit_theorem_piece.values() for p in ps}
        desc = self.unit_descendants()
        changed = True
        while changed:
            changed = False
            for p in M.pieces:
                d = dest.get(p.gid)
                if d is None or d[0] == 'unused':
                    continue
                for q in self.deps(p):
                    dq = dest.get(q.gid)
                    if not dq or dq[0] != 'unit' or dq == d:
                        continue
                    if q.gid in theorem_pieces:
                        if d[0] in BOTTOM:
                            msg = (f'{p.names[:1] or p.file} ({d[0]}) uses unit theorem '
                                   f'{q.names[:1]} of {dq[1]}')
                            if msg not in self.report['bottom_uses_unit_theorem']:
                                self.report['bottom_uses_unit_theorem'].append(msg)
                        continue
                    if d[0] == 'unit' and dq[1] in desc.get(d[1], ()):
                        continue
                    new = ('Definitions' if self._kind(q) == 'def' else 'Library', q.file)
                    self.report['moved_down'].append(
                        f'{q.names[:1] or q.file}: {dq[1]} -> {new[0]} (used by '
                        f'{p.names[:1] or p.file} in {d[1] if d[0] == "unit" else d[0]})')
                    dest[q.gid] = new
                    changed = True
            for p in M.pieces:
                if p.kind == 'comment' and getattr(p, 'anchor', None) is not None:
                    dest[p.gid] = dest[p.anchor.gid]

    def unit_theorem_gids(self):
        return {p.gid for ps in self.unit_theorem_piece.values() for p in ps}

    def unit_descendants(self):
        children = defaultdict(set)
        for a, b in self.S.edges:
            children[a].add(b)
        out = {}

        def walk(u, stack=()):
            if u in out:
                return out[u]
            res = set()
            for c in children[u]:
                if c not in stack:
                    res |= {c} | walk(c, stack + (u,))
            out[u] = res
            return res
        for u in self.S.units:
            walk(u)
        return out

    SIMP_TACTICS = re.compile(r'\b(simp|simpa|simp_all|dsimp|aesop|field_simp|norm_num|simp_rw|'
                              r'simp_arith)\b')
    LOCAL_KW = re.compile(r'\b(theorem|lemma|def|abbrev|instance|structure|class|inductive|opaque)\b')

    def _local_region(self, L):
        """Pieces after L in its file while L's innermost scope is still open."""
        n = len(L.scope)
        out = []
        for q in self.M.files[L.module].pieces[L.index + 1:]:
            if len(q.scope) < n or any(q.scope[i][0] is not L.scope[i][0] for i in range(n)):
                if q.kind != 'context':
                    break
                continue
            if q.kind in ('decl', 'global'):
                out.append(q)
        return out

    def _colocate(self):
        """Declarations with a local attribute (`@[local simp] lemma`, `local instance`) act only in
        their own file and scope: the pieces in that scope that use them must stay in the same
        file.  Likewise a `private` declaration and its users.  Each such group gets a file of its
        own, in the destination of most of its members."""
        M, dest = self.M, self.dest
        parent = {}

        def find(x):
            while parent.setdefault(x, x) != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        self.local_effect = []
        self.reducibility_groups = []
        for L in M.pieces:
            if L.kind == 'global' and not re.match(r'\s*scoped', L.code):
                # attribute commands creating local attributes: attribute [simps (attr := local simp)]
                m = None
                head = L.code.split(']', 1)[0] if L.code.lstrip().startswith('attribute') else ''
                if not re.search(r'\blocal\b', head):
                    continue
            elif L.kind != 'decl':
                continue
            else:
                m = self.LOCAL_KW.search(L.code)
                head = L.code[:m.start()] if m else L.code
            private = bool(re.search(r'\bprivate\b', head))
            if not re.search(r'\blocal\b', head) and not private:
                continue
            self.local_effect.append(L)
            # which later pieces may use the local attribute: those that use L, and those whose
            # proofs run a tactic that consults it (simp set, grind, fun_prop; instances: all)
            pats = []
            if re.search(r'\blocal\s+instance\b', head) or (m and m.group(1) == 'instance'
                                                            and re.search(r'\blocal\b', head)):
                pats.append(re.compile(''))
            if 'simp' in head:
                pats.append(self.SIMP_TACTICS)
            if 'grind' in head:
                pats.append(re.compile(r'\bgrind\b'))
            if 'fun_prop' in head:
                pats.append(re.compile(r'\b(fun_prop|continuity|measurability)\b'))
            region = self._local_region(L)
            if private:   # a private declaration is visible in its whole file, only there
                region = [q for q in M.files[L.module].pieces[L.index + 1:] if q.kind in ('decl', 'global')]
            for q in region:
                tactic_user = (self.dest.get(q.gid, ('',))[0] in BOTTOM and
                               self.dest.get(L.gid, ('',))[0] in BOTTOM and
                               any(pt.search(q.code) for pt in pats))
                if L in self.deps(q) or tactic_user:
                    a, b = find(q.gid), find(L.gid)
                    if a != b:
                        parent[max(a, b)] = min(a, b)
        # repair level 2 (data/colocate.tsv): a declaration that fails even with its whole
        # environment stays in one file with what it uses from its own original file
        listed = set()
        if COLOCATE.exists():
            for line in COLOCATE.read_text().splitlines():
                if line.strip() and not line.startswith('#'):
                    listed.add(tuple(line.split('\t')[:2]))
        self.colocated = []
        for p in M.pieces:
            if (p.file, p.names[0] if p.names else str(p.start)) not in listed:
                continue
            self.colocated.append(p)
            for q in self.deps(p):
                if q.module == p.module and dest.get(q.gid, ('',))[0] in BOTTOM + ('unused',) and \
                        q.kind in ('decl', 'global'):
                    a, b = find(q.gid), find(p.gid)
                    if a != b:
                        parent[max(a, b)] = min(a, b)
        # `attribute [irreducible] x` must sit in x's file; the pieces between x and it that use x
        # (and saw x unfolded) must be in that file too, before the attribute
        for p in M.pieces:
            if p.kind != 'global' or p.names or not re.match(r'\s*attribute\s*\[[^\]]*reducible', p.code):
                continue
            for t in getattr(p, 'attr_targets', ()):
                if t.module != p.module:
                    continue
                self.reducibility_groups.append((p, t))
                for g in (p.gid, t.gid):
                    a, b = find(g), find(t.gid)
                    if a != b:
                        parent[max(a, b)] = min(a, b)
                for q in M.pieces[t.gid + 1:p.gid]:
                    if q.kind in ('decl', 'global') and t in self.deps(q):
                        a, b = find(q.gid), find(t.gid)
                        if a != b:
                            parent[max(a, b)] = min(a, b)
        groups = defaultdict(list)
        for g in list(parent):
            groups[find(g)].append(g)
        # convex closure: a piece used (transitively) by a member and using (transitively) a
        # member must be in the same file too, or the imports would form a cycle
        changed = True
        while changed:
            changed = False
            for root in list(groups):
                members = set(groups[root])
                if len(members) < 2:
                    continue
                lo, hi = min(members), max(members)
                below = set()     # pieces in (lo, hi) that reach a member
                for g in range(lo, hi + 1):
                    p = M.pieces[g]
                    if g in members or g not in dest:
                        continue
                    if any(q.gid in members or q.gid in below for q in self.deps(p)
                           if lo <= q.gid <= hi):
                        below.add(g)
                above = set()     # ... and are reached from a member
                for g in range(hi, lo - 1, -1):
                    if g in members:
                        for q in self.deps(M.pieces[g]):
                            if q.gid in below:
                                above.add(q.gid)
                    elif g in above:
                        for q in self.deps(M.pieces[g]):
                            if q.gid in below:
                                above.add(q.gid)
                extra = above - members
                if extra:
                    for g in extra:
                        r = find(g)
                        if r != root and r in groups:
                            for h in groups.pop(r):
                                parent[h] = root
                                groups[root].append(h)
                        else:
                            parent[g] = root
                            groups[root].append(g)
                        self.report['added_for_local_attribute'].append(
                            f'{M.pieces[g].names[:1] or M.pieces[g].file}')
                    groups[root] = sorted(set(groups[root]))
                    changed = True
        self.group_of = {}
        # pieces outside a group that the group's members need (transitively, inside its range):
        # they must not share a file with anything that imports the group's file
        self.group_needed = defaultdict(set)
        for root, members in groups.items():
            if len(members) < 2:
                continue
            ms = set(members)
            hi = max(ms)
            module = M.pieces[root].module
            need = set()
            for g in range(hi, -1, -1):
                if M.pieces[g].module != module:
                    break
                if g in ms or g in need:
                    for q in self.deps(M.pieces[g]):
                        if q.module == module and q.gid not in ms:
                            need.add(q.gid)
            for g in need:
                self.group_needed[g].add(root)
        for root, members in groups.items():
            if len(members) < 2:
                continue
            # the group goes where most of its members already are (a unit, if it has a unit
            # member); unreachable members only decide when nothing is reachable
            ds = [dest[g] for g in members if g in dest]
            units = sorted({d for d in ds if d[0] == 'unit'})
            live = [d for d in ds if d[0] != 'unused'] or ds
            if units:
                target = units[0]
                if len(units) > 1:
                    self.report['colocation_conflict'].append(
                        f'{M.pieces[root].names[:1]}: its users are in units {[u[1] for u in units]}')
            else:
                order = {'Definitions': 0, 'Library': 1, 'Bookkeeping': 2, 'unused': 3}
                cnt = Counter(d for d in live)
                target = min(cnt, key=lambda d: (-cnt[d], order[d[0]]))
            for g in members:
                if target[0] != 'unit':
                    self.group_of[g] = root
                if dest[g] != target:
                    p = M.pieces[g]
                    if dest[g][0] == 'unit' or (target[0] == 'unit' and g in self.unit_theorem_gids()):
                        self.report['colocation_conflict'].append(
                            f'{p.names[:1]} ({dest[g]}) uses local-attribute declaration '
                            f'{M.pieces[root].names[:1]} ({target})')
                        self.group_of.pop(g, None)
                        continue
                    self.report['moved_for_local_attribute'].append(
                        f'{p.names[:1] or p.file}: {dest[g][0]} -> {target[0]} (with '
                        f'{M.pieces[root].names[:1]}, {M.pieces[root].file}:{M.pieces[root].start})')
                    dest[g] = target
        for p in M.pieces:
            if p.kind == 'comment' and getattr(p, 'anchor', None) is not None:
                dest[p.gid] = dest[p.anchor.gid]

    def _after_colocate_check(self):
        """Pieces moved into a unit for a local attribute must not be needed by the bottom layer."""
        M, dest = self.M, self.dest
        for p in M.pieces:
            d = dest.get(p.gid)
            if not d or d[0] not in BOTTOM:
                continue
            for q in self.deps(p):
                dq = dest.get(q.gid)
                if dq and dq[0] == 'unit' and q.gid not in self.unit_theorem_gids():
                    self.report['colocation_conflict'].append(
                        f'{q.names[:1]} was kept in unit {dq[1]} with a local attribute but '
                        f'{p.names[:1]} ({d[0]}) needs it')

    def _full_env(self):
        """Declarations listed in data/full_env.tsv get their whole original environment: every
        earlier visible piece of the bottom layer (not unit files, not unused/)."""
        M, dest = self.M, self.dest
        self.full_env = []
        if not self.full_env_listed:
            return
        for p in M.pieces:
            key = (p.file, p.names[0] if p.names else str(p.start))
            if key not in self.full_env_listed:
                continue
            self.full_env.append(key)
            attr = re.compile(r'@\[[^\]]*\b(simp|simps|grind|instance|fun_prop|ext|norm_cast)\b|'
                              r'(^|\s)instance\b|^\s*attribute\b')
            for q in M.pieces[:p.gid]:
                if q.kind not in ('decl', 'global') or not \
                        (q.module == p.module or q.module in M.visible[p.module]):
                    continue
                d = dest.get(q.gid, ('',))
                if d[0] == 'unit' and d != dest.get(p.gid) and q.gid not in self.unit_theorem_gids() \
                        and attr.search(q.code.split(':=', 1)[0]):
                    # an auxiliary of another unit that shapes p's simp set / instances: move it
                    # down so that p can import it
                    new = ('Definitions' if self._kind(q) == 'def' else 'Library', q.file)
                    self.report['moved_down_for_environment'].append(
                        f'{q.names[:1] or q.file}: unit {d[1]} -> {new[0]} (environment of {key[1]})')
                    dest[q.gid] = d = new
                if d[0] == 'unused' and attr.search(q.code.split(':=', 1)[0]):
                    # judged unreachable, but it shapes the simp set / instances p was elaborated with
                    new = ('Definitions' if self._kind(q) == 'def' else 'Library', q.file)
                    self.report['moved_from_unused_for_environment'].append(
                        f'{q.names[:1] or q.file}: unused -> {new[0]} (environment of {key[1]})')
                    dest[q.gid] = d = new
                    self.reachable.add(q.gid)
                if d[0] in BOTTOM:
                    p.dependents_extra.add(q)
