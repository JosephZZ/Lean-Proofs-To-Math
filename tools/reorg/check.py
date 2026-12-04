"""Mechanical check that the new tree is a pure MOVE of the original project.

Independent of placement and of compiling: it only reads the two trees.

1. Split every original file (src/**/*.lean) and every new file into pieces (leanparse).
   Blocks = declaration pieces (with their doc comments and attributes), global commands and
   comment runs.  Import lines and scope commands are not blocks.
2. The multiset of SHA-256 hashes of the original blocks must equal that of the new blocks: every
   original block appears in the new tree exactly as many times as in the original (once, for all
   but literally repeated texts), and nothing else appears.
3. Every non-block piece of the new tree must be generated material of an allowed kind:
     - an `import` line;
     - `section` or `end` / `end <name>`;
     - a byte-for-byte copy of an original scope piece (namespace/section openers and the commands
       open, variable, universe, include, omit, set_option, seal, unseal, attribute [local ...],
       attribute [-...], local notation/grind_pattern) — the scope in effect at the original
       location, reproduced.
4. Line level: every non-blank line of a new file lies in a block or in an allowed piece.
5. Parser-independent cross-check with Lean's own declaration ranges (.ilean files of the original
   build): for every declaration, the source text of its range (whole lines) occurs in the new
   tree exactly as often as in the original sources, and never inside generated material.
Exit status 0 iff all checks pass.
"""
import hashlib
import sys
from collections import Counter
from pathlib import Path

import leanparse

BLOCK_KINDS = ('decl', 'global', 'comment')
NEW_DIRS = ('Definitions', 'Library', 'Bookkeeping', 'RHUnits', 'unused')


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def pieces_of(root, rel):
    text = (root / rel).read_text()
    ps = leanparse.split(str(rel), text)
    problem = leanparse.reassemble(text, ps)
    if problem:
        raise ValueError(f'{rel}: {problem}')
    return text, ps


def check(original_src, new_root, out=sys.stdout):
    original_src, new_root = Path(original_src), Path(new_root)
    ok = True
    res = {}
    orig_blocks = Counter()
    orig_where = {}
    orig_context = set()
    orig_files = sorted(p.relative_to(original_src) for p in original_src.rglob('*.lean'))
    orig_kinds = Counter()
    for rel in orig_files:
        _, ps = pieces_of(original_src, rel)
        for p in ps:
            if p.kind in BLOCK_KINDS:
                h = sha(p.text)
                orig_blocks[h] += 1
                orig_where.setdefault(h, f'{rel}:{p.start}')
                orig_kinds[p.kind] += 1
            elif p.kind == 'context':
                orig_context.add(p.text)
            elif p.kind != 'import':
                orig_kinds['other:' + p.kind] += 1
    new_blocks = Counter()
    new_where = {}
    generated = Counter()
    bad_generated = []
    stray = []
    new_files = []
    for d in NEW_DIRS:
        new_files += sorted(p.relative_to(new_root) for p in (new_root / d).rglob('*.lean'))
    for p in new_root.rglob('*.lean'):
        rel = p.relative_to(new_root)
        if rel.parts[0] not in NEW_DIRS and rel.parts[0] != '.lake':
            stray.append(str(rel))
    line_problems = []
    for rel in new_files:
        text, ps = pieces_of(new_root, rel)
        covered = [False] * len(text.split('\n'))
        for p in ps:
            allowed = False
            if p.kind in BLOCK_KINDS:
                h = sha(p.text)
                new_blocks[h] += 1
                new_where.setdefault(h, f'{rel}:{p.start}')
                allowed = True
            elif p.kind == 'import':
                if all(l.split()[:1] == ['import'] and len(l.split()) == 2
                       for l in p.text.split('\n') if l.strip()):
                    generated['import'] += sum(1 for l in p.text.split('\n') if l.strip())
                    allowed = True
            elif p.kind == 'context':
                t = p.text
                if t == 'section':
                    generated['section'] += 1
                    allowed = True
                elif t == 'end' or (t.startswith('end ') and len(t.split()) == 2 and '\n' not in t):
                    generated['end'] += 1
                    allowed = True
                elif t in orig_context:
                    w = p.words[0]
                    if w == 'noncomputable':
                        w = 'noncomputable section'
                    elif w == 'attribute':
                        w = 'attribute [local/-]'
                    generated['copy of original: ' + w] += 1
                    allowed = True
            if not allowed:
                bad_generated.append(f'{rel}:{p.start}: {p.kind} {p.text[:80]!r}')
            else:
                for j in range(p.start - 1, p.end):
                    covered[j] = True
        for j, line in enumerate(text.split('\n')):
            if line.strip() and not covered[j]:
                line_problems.append(f'{rel}:{j + 1}: {line[:80]!r}')
    # 5. Lean's declaration ranges
    ilean_root = original_src.parent / '.lake' / 'build' / 'lib' / 'lean'
    def line_index(root, files):
        seq = []
        for r in files:
            seq.append('\x00')
            seq.extend((root / r).read_text().split('\n'))
        idx = {}
        for k, line in enumerate(seq):
            idx.setdefault(line, []).append(k)
        return seq, idx

    def occurrences(seq, idx, snippet):
        n = len(snippet)
        return sum(1 for k in idx.get(snippet[0], ()) if seq[k:k + n] == snippet)
    orig_seq, orig_idx = line_index(original_src, orig_files)
    new_seq, new_idx = line_index(new_root, new_files)
    range_problems = []
    checked = 0
    if ilean_root.exists():
        import json
        for rel in orig_files:
            il = ilean_root / rel.with_suffix('.ilean')
            if not il.exists():
                range_problems.append(f'{rel}: no .ilean')
                continue
            lines = (original_src / rel).read_text().split('\n')
            for name, span in json.loads(il.read_text())['decls'].items():
                snippet = lines[span[0]:span[2] + 1]
                checked += 1
                a = occurrences(orig_seq, orig_idx, snippet)
                b = occurrences(new_seq, new_idx, snippet)
                if a != b:
                    range_problems.append(f'{name} ({rel}:{span[0] + 1}): {a} times in the original, '
                                          f'{b} in the new tree')
        res['declaration ranges checked (.ilean)'] = checked
        res['declaration ranges with a different count'] = len(range_problems)
    else:
        range_problems.append(f'{ilean_root} missing')
    for b in range_problems[:20]:
        print(f'RANGE {b}', file=out)
    missing = orig_blocks - new_blocks
    extra = new_blocks - orig_blocks
    duplicated = [h for h, c in new_blocks.items() if c > orig_blocks.get(h, 0)]
    res['original files'] = len(orig_files)
    res['original blocks'] = sum(orig_blocks.values())
    res['original blocks by kind'] = dict(orig_kinds)
    res['distinct original block texts'] = len(orig_blocks)
    res['new files'] = len(new_files)
    res['new blocks'] = sum(new_blocks.values())
    res['missing blocks'] = sum(missing.values())
    res['extra blocks'] = sum(extra.values())
    res['blocks appearing more often than in the original'] = len(duplicated)
    res['generated lines/pieces by kind'] = dict(sorted(generated.items()))
    res['disallowed generated pieces'] = len(bad_generated)
    res['uncovered lines'] = len(line_problems)
    res['stray .lean files'] = len(stray)
    for h in list(missing)[:20]:
        print(f'MISSING block from {orig_where[h]}', file=out)
    for h in list(extra)[:20]:
        print(f'EXTRA block at {new_where[h]}', file=out)
    for b in bad_generated[:20]:
        print(f'DISALLOWED {b}', file=out)
    for b in line_problems[:20]:
        print(f'UNCOVERED {b}', file=out)
    for s in stray[:20]:
        print(f'STRAY {s}', file=out)
    ok = not (missing or extra or bad_generated or line_problems or stray or range_problems)
    res['PASS'] = ok
    return ok, res


if __name__ == '__main__':
    import json
    ok, res = check(sys.argv[1], sys.argv[2])
    print(json.dumps(res, indent=1, ensure_ascii=False))
    sys.exit(0 if ok else 1)
