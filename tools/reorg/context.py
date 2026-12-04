"""Scopes and textual references.

``track(model)`` walks every file and records, for each piece, the scope stack in effect at its
position: a tuple of frames, each frame = (opening piece or None for the file root, tuple of the
context pieces issued in that frame before the position).  Reproducing those frames in a new file
reproduces exactly the namespaces, sections, `open`, `variable`, `universe`, `include`, `omit`,
`set_option`, `seal`, `unseal`, local attributes and local notation in effect.

``references(model)`` resolves the identifiers written in each piece (outside comments and
strings) to project declarations visible at that position.  This over-approximates the textual
references (`simp [foo]` with `foo` unused, names in `variable` binders, `seal foo`, ...).
"""
import re
from collections import defaultdict

IDENT = re.compile(r"(?<![\w'.₀-₉ₐ-ₜᵢ-ᵪⱼ!?])(_root_\.)?([^\W\d][\w'₀-₉ₐ-ₜᵢ-ᵪⱼ!?]*(?:\.[^\W\d][\w'₀-₉ₐ-ₜᵢ-ᵪⱼ!?]*)*)",
                   re.UNICODE)
DOT_IDENT = re.compile(r"(?<![\w'.)\]}⟩!?₀-₉ₐ-ₜᵢ-ᵪⱼ])\.([^\W\d][\w'₀-₉ₐ-ₜᵢ-ᵪⱼ!?]*)", re.UNICODE)
KEYWORDS = {'theorem', 'lemma', 'def', 'abbrev', 'instance', 'structure', 'class', 'inductive',
            'fun', 'by', 'have', 'show', 'from', 'let', 'in', 'at', 'with', 'match', 'if', 'then',
            'else', 'do', 'where', 'open', 'variable', 'namespace', 'section', 'end', 'simp', 'rw',
            'exact', 'intro', 'Type', 'Prop', 'Sort', 'calc', 'obtain', 'using', 'only'}


class Frame:
    __slots__ = ('opener', 'kind', 'name', 'ncomp', 'cmds')

    def __init__(self, opener, kind, name, ncomp):
        self.opener, self.kind, self.name, self.ncomp = opener, kind, name, ncomp
        self.cmds = []


def opener_info(p):
    words = p.words
    if words[0] == 'namespace':
        return 'namespace', words[1], len(words[1].split('.'))
    if words[0] == 'noncomputable':
        name = words[2] if len(words) > 2 else ''
    else:
        name = words[1] if len(words) > 1 else ''
    return 'section', name, len(name.split('.')) if name else 1


def track(model):
    """Set p.scope (tuple of (opener, cmds)) and p.namespace for every piece."""
    problems = []
    for m in model.order:
        f = model.files[m]
        stack = [Frame(None, 'root', '', 0)]
        for p in f.pieces:
            p.scope = tuple((fr.opener, tuple(fr.cmds)) for fr in stack)
            p.namespace = '.'.join(fr.name for fr in stack if fr.kind == 'namespace')
            p.opens = opens_of(stack)
            if p.kind != 'context':
                continue
            w = p.words[0]
            if w == 'namespace' or w == 'section' or (w == 'noncomputable' and 'section' in p.words[:2]):
                kind, name, ncomp = opener_info(p)
                stack.append(Frame(p, kind, name, ncomp))
            elif w == 'end':
                name = p.words[1] if len(p.words) > 1 and p.code.split('\n')[0].strip() != 'end' else ''
                need = len(name.split('.')) if name else 1
                popped = []
                while need > 0 and len(stack) > 1:
                    fr = stack.pop()
                    popped.append(fr)
                    need -= fr.ncomp
                names = '.'.join(fr.name for fr in reversed(popped) if fr.name)
                if need != 0 or names != name:
                    problems.append(f'{f.rel}:{p.start}: `{p.text.strip()}` closes {names!r}')
            else:
                stack[-1].cmds.append(p)
        if len(stack) > 1:
            pass  # scopes left open at the end of a file close implicitly
    return problems


OPEN_SKIP = {'in', 'hiding', 'renaming', 'scoped', 'open', 'export', '→', '=>'}


def opened_names(p):
    """Namespaces opened by an `open` command (text), without the selective lists."""
    code = re.sub(r'\([^)]*\)', ' ', p.code)
    out = []
    for line_cmd in re.split(r'\bopen\b', code)[1:]:
        for w in line_cmd.split():
            if w in ('in', 'hiding', 'renaming'):
                break
            if w in OPEN_SKIP or not re.match(r"^[^\W\d][\w'.₀-₉]*$", w):
                break
            out.append(w)
    return out


def open_variants(o, namespace, earlier_opens):
    """The namespaces `open o` may denote (Lean tries the current namespaces and earlier opens)."""
    if o.startswith('_root_.'):
        return [o[len('_root_.'):]]
    ns = namespace.split('.') if namespace else []
    out = [o] + ['.'.join(ns[:i]) + '.' + o for i in range(1, len(ns) + 1)]
    out += [e + '.' + o for e in earlier_opens if not e.startswith('_root_.')]
    out += [e[len('_root_.'):] + '.' + o for e in earlier_opens if e.startswith('_root_.')]
    return out


def opens_of(stack):
    out = []
    for fr in stack:
        for c in fr.cmds:
            if c.words[0] == 'open':
                out.extend(opened_names(c))
    return out


def own_prefixes(p):
    """Namespace prefixes a declaration's own (dotted) names open for its body."""
    out = set()
    for n in getattr(p, 'names', ()):
        parts = n.split('.')
        for i in range(1, len(parts)):
            out.add('.'.join(parts[:i]))
    return out


class Resolver:
    """Map identifiers to project declarations (by name suffix), restricted to visible ones."""

    def __init__(self, model, names):
        # names: name -> piece (all project declaration names, plus export aliases)
        self.model = model
        self.by_suffix = defaultdict(list)
        for n, piece in names.items():
            parts = n.split('.')
            for i in range(len(parts)):
                self.by_suffix['.'.join(parts[i:])].append((n, piece))

    def visible(self, piece, target):
        if target is piece:
            return False
        if target.module == piece.module:
            return target.start < piece.start
        return target.module in self.model.visible[piece.module]

    def resolve(self, piece, extra_opens=(), fields=False):
        prefixes = {''}
        ns = piece.namespace.split('.') if piece.namespace else []
        for i in range(1, len(ns) + 1):
            prefixes.add('.'.join(ns[:i]))
        opens = list(piece.opens) + list(extra_opens)
        for o in opens:
            prefixes.add(o)
            for i in range(1, len(ns) + 1):
                prefixes.add('.'.join(ns[:i]) + '.' + o)
        prefixes |= own_prefixes(piece)
        # `open X in` prefixes inside the piece itself
        if re.search(r'\bopen\b', piece.code):
            for o in opened_names(piece):
                prefixes.add(o)
                for i in range(1, len(ns) + 1):
                    prefixes.add('.'.join(ns[:i]) + '.' + o)
        found = {}
        for m in IDENT.finditer(piece.code):
            root, ident = m.group(1), m.group(2)
            if ident in KEYWORDS:
                continue
            if fields and '.' in ident and not self.by_suffix.get(ident):
                # generalized field notation `x.foo` on a variable: any visible `T.foo`, when that
                # is not too ambiguous (used for scope commands such as `variable`)
                last = ident.rsplit('.', 1)[1]
                cands = [(n, t) for n, t in self.by_suffix.get(last, ())
                         if n.endswith('.' + last) and self.visible(piece, t)]
                if len(cands) <= 5:
                    for n, t in cands:
                        found[n] = t
            for n, target in self.by_suffix.get(ident, ()):
                prefix = n[:len(n) - len(ident)].rstrip('.')
                if root and prefix:
                    continue
                if prefix not in prefixes:
                    continue
                if not self.visible(piece, target):
                    continue
                found[n] = target
        # anonymous-constructor dot notation `.foo` (resolved from the expected type): any visible
        # `T.foo`, when that is not too ambiguous
        for m in DOT_IDENT.finditer(piece.code):
            ident = m.group(1)
            cands = [(n, t) for n, t in self.by_suffix.get(ident, ())
                     if n.endswith('.' + ident) and self.visible(piece, t)]
            if len(cands) <= 5:
                for n, t in cands:
                    found[n] = t
        return found
