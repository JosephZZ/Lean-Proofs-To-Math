"""Collect the corrected published precise statements and their Lean targets -> items.json.

theorem_eps : unit whose self-contained precise statement (editor_precise_statement) was corrected
theorem_body: unit whose published theorem statement (section body) was corrected but not the precise statement
proposition : appendix entry (P__ key) whose statement was corrected
inline      : result proved inside its parent's section, statement corrected (split_apply14/child_stmts.json)
"""
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.argv = sys.argv[:1]
import recheck as R  # noqa: E402

C = R.CORR
SKIP = []


def load(p):
    return json.loads(Path(p).read_text())


def used_constants(item_id, name, skel):
    d = HERE / 'lean' / item_id
    d.mkdir(parents=True, exist_ok=True)
    header = skel['text'].partition('\n\n')[0]
    body = ('open Lean Elab Command in\nrun_cmd do\n  let env ← getEnv\n  let some d := env.find? ' + json.dumps(name, ensure_ascii=False)
            + '.toName\n    | throwError "missing"\n  logInfo m!"CONSTS{(Lean.toJson (d.type.getUsedConstants.map toString)).compress}"\n')
    p = d / '000-consts.lean'
    p.write_text(header + '\nimport Lean\n\n' + body)
    msgs, _ = R.compile_lean(p)
    for m in msgs:
        t = m.get('data', '')
        if t.startswith('CONSTS'):
            return json.loads(t[6:])
    raise RuntimeError(f'{name}: ' + ' | '.join(R.errors_of(msgs))[:500])


KIND = re.compile(r'^\s*(?:@\[[^\]]*\]\s*)*(?:(?:private|protected|noncomputable|unsafe|partial|nonrec)\s+)*'
                  r'(theorem|lemma|def|abbrev|instance|structure|class|inductive|opaque)\b', re.M)


def deps_for(item_id, name, skel):
    forb = R.forbidden(name)
    consts = [c for c in used_constants(item_id, name, skel) if c in R.INDEX and not R.is_forbidden(c, forb)]
    deps, defs = [], []
    srcs = {}
    for c in consts:
        s = R.def_source(c)
        k = KIND.search(re.sub(r'/--.*?-/', '', s or '', flags=re.S))
        kind = k[1] if k else '?'
        if kind in ('theorem', 'lemma'):
            continue
        srcs[c] = (kind, s)
    if srcs:
        fake = R.Item(dict(id=item_id, skel=skel, lean=name))
        sig = fake.check_names(list(srcs), refuse=True)
        for c, (kind, s) in srcs.items():
            deps.append(dict(name=c, kind=kind, lean_statement=sig.get(c)))
            if s:
                defs.append(dict(name=c, kind=kind, source=s[:R.__dict__.get('SOURCE_LIMIT', 6000)]))
    return deps, defs


def unit_items():
    out = []
    for u in sorted(k for k in os.listdir(C) if re.fullmatch(r'U[0-9.]+', k) and (C / k / 'changes.json').exists()):
        ch = load(C / u / 'changes.json')
        if not any(e['kind'] == 'statement' for e in ch['edits']):
            continue
        iss = load(C / u / 'issues.json')
        st = load(Path(iss['dir']) / 'state.json')
        skel = st['skeleton']
        lean = ch['lean']
        assert skel['original'].split('@')[0] == lean.split('@')[0], (u, skel['original'], lean)
        ver = st.get('last_verified') or st.get('last_checked') or {}
        ed = (ver.get('confirmed') or {}).get('editor') or st['confirmed']['editor']
        corr = [x for x in (ed.get('correspondence') or []) if x.get('lean') != lean]
        runs = sorted(Path(iss['dir']).glob('lean-inputs-*.json'), key=lambda p: int(p.stem.split('-')[-1]))
        li = load(runs[-1]) if runs else {'dependencies': [], 'definitions': []}
        forb = R.forbidden(lean)
        deps = [d for d in li['dependencies'] if d.get('kind') not in ('thm',) and not R.is_forbidden(d['name'], forb)]
        defs = [d for d in li['definitions'] if not R.is_forbidden(d['name'], forb)]
        if (C / u / 'editor_precise_statement.txt').exists():
            english, context, cls = (C / u / 'editor_precise_statement.txt').read_text().strip(), '', 'theorem_eps'
        else:
            body = load(C / u / 'corrected.json')['body']
            m = re.search(r'(?m)^\*\*Theorem(?: [0-9.]+)?\.\*\*', body)
            if not m:
                SKIP.append(f'{u}: no own theorem block in the body')
                continue
            rest = body[m.start():]
            stmt = re.split(r'(?m)^(?:\*Proof|\*\*Proof|\*\*\d+\.|#|\*\*[A-Z])', rest[2:])[0]
            english = (rest[:2] + stmt).strip()
            hit = [e for e in ch['edits'] if e['kind'] == 'statement' and e['new'] in english]
            if not hit:
                SKIP.append(f'{u}: statement edits only in the section introduction or in restated child statements '
                            f'(the unit\'s own theorem statement is unchanged)')
                continue
            context = ' '.join(body[:m.start()].split()[:2500])
            cls = 'theorem_body'
        out.append(dict(id=u, cls=cls, unit=u, lean=lean, english=english, context=context, skel=skel,
                        correspondence=corr, deps=deps, defs=defs, run_dir=iss['dir']))
    return out


def decl_item(item_id, cls, unit, lean, english):
    row = R.INDEX.get(lean)
    if not row:
        return None, f'{lean}: not in index.tsv'
    skel = R.skeleton_for(lean, row['original_file'], int(row['original_line']))
    skel['original'] = lean
    try:
        deps, defs = deps_for(item_id, lean, skel)
    except RuntimeError as e:
        return None, str(e)
    return dict(id=item_id, cls=cls, unit=unit, lean=lean, english=english, context='', skel=skel, correspondence=[],
                deps=deps, defs=defs), None


def prop_items():
    out, skipped, seen = [], [], set()
    keys = sorted(k for k in os.listdir(C) if k.startswith('P__') and (C / k / 'changes.json').exists())
    keys.sort(key=lambda k: '@' in k)
    for k in keys:
        ch = load(C / k / 'changes.json')
        if not any(e['kind'] == 'statement' for e in ch['edits']):
            continue
        lean = ch['lean']
        if lean in seen:
            continue
        seen.add(lean)
        english = load(C / k / 'corrected.json')['statement']
        it, err = decl_item('P__' + lean, 'proposition', ch.get('unit'), lean, english)
        (out.append(it) if it else skipped.append(err))
    return out, skipped


def inline_items():
    out, skipped = [], []
    d = load(R.W / 'split_apply14' / 'child_stmts.json')
    for name, v in sorted(d.items()):
        if v['corrected'] == v['english']:
            continue
        it, err = decl_item('I__' + name, 'inline', None, name, v['corrected'])
        (out.append(it) if it else skipped.append(err))
    return out, skipped


if __name__ == '__main__':
    items = unit_items()
    p, ps = prop_items()
    i, is_ = inline_items()
    allit = items + p + i
    (HERE / 'items.json').write_text(json.dumps(allit, ensure_ascii=False, indent=1))
    from collections import Counter
    (HERE / 'skipped.json').write_text(json.dumps(SKIP + ps + is_, ensure_ascii=False, indent=1))
    print(Counter(x['cls'] for x in allit), 'skipped', SKIP + ps + is_)
