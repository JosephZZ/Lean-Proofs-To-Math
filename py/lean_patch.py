"""Incremental `patch` for the Lean prover: replace or add named top-level declarations.

The prover sends the full text of one or more top-level declarations; each one whose name
already occurs in its last checked file replaces that declaration (doc comment and attributes
included), each new one is inserted before the next replaced declaration of the same patch, or
else before the file's target theorem (`*_rec` / `v2_fidelity`), or else before the closing
`end` lines. The result is an ordinary whole file, compiled exactly like `check`.
"""
import re

from lean_syntax import IDENT, mask

MODIFIERS = r'(?:(?:private|protected|noncomputable|unsafe|partial|nonrec|scoped|local)\s+)*'
DECLARATION = re.compile(r'(?:@\[[^\]]*\]\s*)*' + MODIFIERS +
                         r'(?:theorem|lemma|def|abbrev|instance|structure|class|inductive|opaque|axiom)\b'
                         r'(?:\s*\([^)]*\))?\s*(' + IDENT + r')?')


def segments(code):
    """Top-level commands as [start, end, name or None]: a command starts at a line whose first
    column is code (not inside a comment or string); a doc comment or attribute line at column 0
    joins the command that follows it."""
    masked = mask(code)
    starts, offset = [], 0
    for raw, plain in zip(code.splitlines(keepends=True), masked.splitlines(keepends=True)):
        if (plain[:1].strip() and not plain.startswith((')', ']', '}', '|', '⟩', '·'))) or raw.startswith(('/--', '@[')):
            starts.append(offset)
        offset += len(raw)
    merged = []
    for start in starts:
        if merged:
            before = re.sub(r'/--.*?-/', '', code[merged[-1]:start], flags=re.S)
            if not re.sub(r'@\[[^\]]*\]', '', before).strip():
                continue  # the previous start was only a doc comment / attribute: it joins this command
        merged.append(start)
    result = []
    for index, start in enumerate(merged):
        end = merged[index + 1] if index + 1 < len(merged) else len(code)
        text = re.sub(r'^\s*/--.*?-/\s*', '', code[start:end], flags=re.S)
        found = DECLARATION.match(text)
        name = found[1] if found and found[1] else None
        result.append([start, end, name.removeprefix('_root_.') if name else None])
    return result


def leading(code):
    """Text before the first top-level command (normally empty)."""
    parts = segments(code)
    return code[:parts[0][0]] if parts else code


def apply(base, patch, target=None):
    """(new file, summary) or raise ValueError with a message for the prover."""
    if not base:
        raise ValueError('patch needs a previous `check` of the whole file in this unit; send `check` first')
    pieces = segments(patch)
    if leading(patch).strip():
        raise ValueError('patch must consist of whole top-level declarations only')
    declarations = []
    for start, end, name in pieces:
        text = patch[start:end]
        if not name:
            first = text.strip().splitlines()[0] if text.strip() else ''
            raise ValueError(f'patch accepts only named declarations (theorem/lemma/def/...); got: {first[:120]}')
        declarations.append((name, text if text.endswith('\n') else text + '\n'))
    names = [name for name, _ in declarations]
    if len(set(names)) != len(names):
        raise ValueError('patch names a declaration twice')
    parts = segments(base)
    position = {}
    for index, (_, _, name) in enumerate(parts):
        if name:
            position.setdefault(name, []).append(index)
    ambiguous = [name for name in names if len(position.get(name, ())) > 1]
    if ambiguous:
        raise ValueError(f'declaration names occur several times in the last checked file: {ambiguous}; send `check`')
    replace = {position[name][0]: text for name, text in declarations if name in position}
    insert = {}
    pending = []
    for name, text in declarations:
        if name in position:
            insert.setdefault(position[name][0], []).extend(pending)
            pending = []
        else:
            pending.append(text)
    if pending:
        anchor = None
        short = (target or '').removeprefix('_root_.').rsplit('.', 1)[-1]
        for index, (_, _, name) in enumerate(parts):
            if name and short and (name == target or name.rsplit('.', 1)[-1] == short):
                anchor = index
        if anchor is None:
            anchor = len(parts)
            while anchor and re.match(r'\s*end\b', base[parts[anchor - 1][0]:parts[anchor - 1][1]]):
                anchor -= 1
        insert.setdefault(anchor, []).extend(pending)
    out = [base[:parts[0][0]] if parts else base]
    for index, (start, end, _) in enumerate(parts):
        out.extend(insert.get(index, ()))
        out.append(replace.get(index, base[start:end]))
    out.extend(insert.get(len(parts), ()))
    code = ''.join(out)
    replaced = [name for name in names if name in position]
    added = [name for name in names if name not in position]
    lines = []
    for start, end, name in segments(code):
        if name:
            lines.append([name, code.count('\n', 0, start) + 1, code.count('\n', 0, end - 1) + 1])
    return code, dict(replaced=replaced, added=added, declarations=lines)
