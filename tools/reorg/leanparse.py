"""Split Lean 4 source files into top-level pieces (commands and comment runs).

The splitter is purely textual.  A Lean source is lexed far enough to know, for every line, whether
it starts inside a comment or a string.  A *piece* starts at a line that begins at column 0, outside
comments and strings, with a command keyword (or an attribute ``@[``, a modifier, or a doc comment
``/--``).  A piece runs up to the line before the next piece; trailing blank lines are not part of
it.  Column-0 comments (``--``, ``/-``, ``/-!``) form a comment piece of their own when the next code
line starts a command; otherwise they stay inside the running command (a comment in a proof).
Comment lines directly below each other form one run; a blank line starts a new run.

Prefix commands ending in ``in`` (``open X in``, ``set_option o v in``, ``omit h in``, ...) are
merged into the command they prefix, and a ``mutual`` block runs to its matching ``end``.

Every piece has a ``kind``:
  decl      a declaration (theorem, def, instance, structure, ...), with its doc comment/attributes
  comment   a run of column-0 comments between commands
  context   a scope/context command: namespace, section, end, open, variable, universe, include,
            omit, set_option, seal, unseal, attribute [local ...], attribute [-...], local notation
  global    another command with a global effect (attribute [simp] x, scoped[NS] attribute,
            export, deriving instance, notation, ...)
  import    an import line
  other     anything else (#check, ...)
The pieces of a file, joined with the blank lines between them, give back the file exactly; see
``reassemble``.
"""
import re

DECL_WORDS = {
    'theorem', 'lemma', 'def', 'abbrev', 'instance', 'structure', 'class', 'inductive', 'opaque',
    'axiom', 'example', 'alias', 'irreducible_def', 'mutual', 'initialize', 'builtin_initialize',
}
MODIFIERS = {'private', 'protected', 'noncomputable', 'nonrec', 'partial', 'unsafe', 'public',
             'scoped', 'local'}
CONTEXT_WORDS = {'namespace', 'section', 'end', 'open', 'variable', 'universe', 'include', 'omit',
                 'set_option', 'seal', 'unseal'}
GLOBAL_WORDS = {'attribute', 'notation', 'notation3', 'infix', 'infixl', 'infixr', 'prefix',
                'postfix', 'macro', 'macro_rules', 'syntax', 'elab', 'elab_rules',
                'declare_syntax_cat', 'add_decl_doc', 'compile_inductive', 'deriving',
                'suppress_compilation', 'unsuppress_compilation', 'register_simp_attr',
                'assert_not_exists', 'run_cmd', 'grind_pattern', 'to_additive_name_hint',
                'export'}
IMPORT_WORDS = {'import', 'prelude'}
PREFIX_IN = {'open', 'set_option', 'omit', 'include', 'seal', 'unseal', 'variable', 'attribute'}

IDENT_CHAR = re.compile(r"[\w'!?₀-₉ₐ-ₜᵢ-ᵪⱼ.]", re.UNICODE)


def line_states(text):
    """Return, for each line, the lexer state at its start: None (code) or 'comment'/'string'."""
    states = []
    depth = 0          # nesting depth of block comments
    in_string = False
    i, n = 0, len(text)
    at_line_start = True
    while i <= n:
        if at_line_start:
            states.append('comment' if depth else 'string' if in_string else None)
            at_line_start = False
        if i == n:
            break
        c = text[i]
        if c == '\n':
            at_line_start = True
            i += 1
            continue
        if in_string:
            if c == '\\':
                i += 2 if i + 1 < n and text[i + 1] != '\n' else 1
                continue
            if c == '"':
                in_string = False
            i += 1
            continue
        if depth:
            if text.startswith('/-', i):
                depth += 1
                i += 2
            elif text.startswith('-/', i):
                depth -= 1
                i += 2
            else:
                i += 1
            continue
        if text.startswith('--', i):
            j = text.find('\n', i)
            i = n if j < 0 else j
            continue
        if text.startswith('/-', i):
            depth = 1
            i += 2
            continue
        if c == '"':
            in_string = True
            i += 1
            continue
        if c == "'" and (i == 0 or not IDENT_CHAR.match(text[i - 1])):
            m = re.match(r"'(\\.|\\x[0-9a-fA-F]{2}|\\u\{[0-9a-fA-F]+\}|[^\\'\n])'", text[i:i + 16])
            if m:
                i += m.end()
                continue
        i += 1
    return states


def code_of(text):
    """The text with comments and string contents blanked out (same length, newlines kept)."""
    out = list(text)
    depth = 0
    in_string = False
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if in_string:
            if c == '\\' and i + 1 < n:
                if text[i + 1] != '\n':
                    out[i + 1] = ' '
                out[i] = ' '
                i += 2
                continue
            if c == '"':
                in_string = False
            elif c != '\n':
                out[i] = ' '
            i += 1
            continue
        if depth:
            if text.startswith('/-', i):
                depth += 1
                out[i] = out[i + 1] = ' '
                i += 2
            elif text.startswith('-/', i):
                depth -= 1
                out[i] = out[i + 1] = ' '
                i += 2
            else:
                if c != '\n':
                    out[i] = ' '
                i += 1
            continue
        if text.startswith('--', i):
            j = text.find('\n', i)
            j = n if j < 0 else j
            for k in range(i, j):
                out[k] = ' '
            i = j
            continue
        if text.startswith('/-', i):
            depth = 1
            out[i] = out[i + 1] = ' '
            i += 2
            continue
        if c == '"':
            in_string = True
            i += 1
            continue
        if c == "'" and (i == 0 or not IDENT_CHAR.match(text[i - 1])):
            m = re.match(r"'(\\.|\\x[0-9a-fA-F]{2}|\\u\{[0-9a-fA-F]+\}|[^\\'\n])'", text[i:i + 16])
            if m:
                for k in range(i + 1, i + m.end() - 1):
                    out[k] = ' '
                i += m.end()
                continue
        i += 1
    return ''.join(out)


WORD = re.compile(r"[^\s\[\]()]+")


def first_words(code_line, count=4):
    return WORD.findall(code_line)[:count]


def head_kind(code_line, raw_line):
    """Classify a column-0 code line: returns 'comment', a piece kind, or None (continuation)."""
    if raw_line.startswith('/--'):
        return 'decl'
    if raw_line.startswith('--') or raw_line.startswith('/-'):
        return 'comment'
    if not raw_line or raw_line[0].isspace():
        return None
    if raw_line.startswith('@['):
        return 'decl'
    words = first_words(code_line)
    if not words:
        return None
    w = words[0]
    if w in IMPORT_WORDS:
        return 'import'
    if w in DECL_WORDS:
        return 'decl'
    if w == 'deriving':
        return 'global' if len(words) > 1 and words[1] == 'instance' else None
    if re.match(r'scoped\s*\[[^\]]*\]\s*(attribute|notation|infix|infixl|infixr|prefix|postfix|'
                r'macro|syntax)\b', code_line):
        return 'global'
    if w in MODIFIERS:
        rest = [x for x in words if x not in MODIFIERS]
        if w == 'noncomputable' and rest and rest[0] == 'section':
            return 'context'
        if w == 'local' and rest and rest[0] in ('notation', 'infix', 'infixl', 'infixr', 'prefix',
                                                 'postfix', 'macro', 'syntax', 'notation3',
                                                 'grind_pattern', 'macro_rules', 'elab'):
            return 'context'
        return 'decl'
    if w in PREFIX_IN:
        m = re.search(r'\sin\s+(@\[|[^\s\[\]()]+)', code_line)
        if m and (m.group(1) == '@[' or m.group(1) in DECL_WORDS or m.group(1) in MODIFIERS):
            return 'decl'
        if m and m.group(1) in ('attribute', 'deriving'):
            return 'global'
    if w in CONTEXT_WORDS:
        return 'context'
    if w == 'attribute':
        # local attributes and attribute erasure (`[-simp]`, `[-instance]`) only act in the
        # current scope; everything else is exported
        return 'context' if re.match(r'attribute\s*\[\s*(local\b|-)', code_line) else 'global'
    if w in GLOBAL_WORDS:
        return 'global'
    if w.startswith('#'):
        return 'other'
    return None


class Piece:
    __slots__ = ('file', 'kind', 'start', 'end', 'text', 'code', 'index', 'module', 'gid', 'names',
                 '__dict__')

    def __init__(self, file, kind, start, end, text, code):
        self.file, self.kind, self.start, self.end, self.text, self.code = (
            file, kind, start, end, text, code)
        self.index = None

    @property
    def words(self):
        return WORD.findall(self.code)[:6]

    def __repr__(self):
        return f'<{self.kind} {self.file}:{self.start}-{self.end} {self.text[:40]!r}>'


def ends_with_in(code_text):
    stripped = code_text.rstrip()
    return re.search(r'(^|\s)in$', stripped) is not None


def split(file, text):
    """Split ``text`` (contents of ``file``) into pieces.  Line numbers are 1-based, inclusive."""
    lines = text.split('\n')
    states = line_states(text)
    code = code_of(text)
    code_lines = code.split('\n')
    assert len(code_lines) == len(lines) == len(states)
    heads = []  # (line index, kind)
    for i, raw in enumerate(lines):
        if states[i] is not None:
            continue
        k = head_kind(code_lines[i], raw)
        if k is not None:
            heads.append((i, k))
    # comment heads count only if the next head (the next code line at column 0 that starts
    # something) comes before any non-blank, non-comment code line
    pieces_heads = []
    for idx, (i, k) in enumerate(heads):
        if k == 'comment':
            nxt = heads[idx + 1][0] if idx + 1 < len(heads) else len(lines)
            ok = True
            for j in range(i, nxt):
                if code_lines[j].strip():
                    ok = False
                    break
            if not ok:
                continue
        pieces_heads.append((i, k))
    # merge consecutive comment heads into one comment run
    merged = []
    for i, k in pieces_heads:
        # comment lines directly below a comment continue its run; a blank line starts a new run
        if k == 'comment' and merged and merged[-1][1] == 'comment' and i > 0 and lines[i - 1].strip():
            continue
        merged.append((i, k))
    # build raw pieces
    raw = []
    for idx, (i, k) in enumerate(merged):
        j = merged[idx + 1][0] if idx + 1 < len(merged) else len(lines)
        e = j - 1
        while e >= i and not lines[e].strip():
            e -= 1
        raw.append([k, i, e])
    # mutual blocks: run to the matching column-0 `end`
    out = []
    idx = 0
    while idx < len(raw):
        k, i, e = raw[idx]
        if k == 'decl' and first_words(code_lines[i])[:1] == ['mutual'] or (
                k == 'decl' and 'mutual' in first_words(code_lines[i])[:2]):
            j = idx + 1
            while j < len(raw) and not (raw[j][0] == 'context' and
                                         first_words(code_lines[raw[j][1]])[:1] == ['end']):
                j += 1
            if j == len(raw):
                raise ValueError(f'{file}:{i + 1}: unterminated mutual block')
            out.append(['decl', i, raw[j][2]])
            idx = j + 1
            continue
        out.append([k, i, e])
        idx += 1
    # a doc comment / attribute / modifier head with no declaration keyword yet belongs to the
    # next piece (`/-- doc -/` then `theorem ...` on the next line)
    joined = []
    carry = None
    for k, i, e in out:
        if carry is not None:
            if k == 'comment':
                continue   # a comment between a doc comment / attribute and its declaration
            i = carry
            carry = None
        if k == 'decl' and not (set(WORD.findall(' '.join(code_lines[i:e + 1]))) &
                                (DECL_WORDS | GLOBAL_WORDS | {'notation', 'infix', 'infixl', 'infixr',
                                                              'section', 'instance'})):
            carry = i
            continue
        joined.append([k, i, e])
    if carry is not None:
        raise ValueError(f'{file}:{carry + 1}: doc comment or attribute without a declaration')
    # merge `... in` prefixes (possibly chained) into the command they prefix
    final = []
    pending = None
    for k, i, e in joined:
        ctext = '\n'.join(code_lines[i:e + 1])
        is_prefix = (k in ('context', 'global') and first_words(ctext)[:1] and
                     first_words(ctext)[0] in PREFIX_IN and ends_with_in(ctext))
        if is_prefix:
            pending = i if pending is None else pending
            continue
        if pending is not None:
            if k in ('comment', 'context'):
                raise ValueError(f'{file}:{i + 1}: `in` prefix followed by a {k} piece')
            i = pending
            pending = None
        final.append([k, i, e])
    if pending is not None:
        raise ValueError(f'{file}: dangling `in` prefix at line {pending + 1}')
    pieces = []
    for k, i, e in final:
        pieces.append(Piece(file, k, i + 1, e + 1, '\n'.join(lines[i:e + 1]),
                            '\n'.join(code_lines[i:e + 1])))
    for n, p in enumerate(pieces):
        p.index = n
    return pieces


def reassemble(text, pieces):
    """Check that the pieces cover ``text`` exactly, up to blank lines between them."""
    lines = text.split('\n')
    covered = [False] * len(lines)
    for p in pieces:
        if '\n'.join(lines[p.start - 1:p.end]) != p.text:
            return f'piece text mismatch at {p.file}:{p.start}'
        for j in range(p.start - 1, p.end):
            if covered[j]:
                return f'overlap at {p.file}:{j + 1}'
            covered[j] = True
    for j, line in enumerate(lines):
        if not covered[j] and line.strip():
            return f'uncovered non-blank line {j + 1}: {line[:60]!r}'
    return None
