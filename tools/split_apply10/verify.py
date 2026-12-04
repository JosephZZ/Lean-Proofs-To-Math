"""Verify the preview build against the baseline (same builder, corrections off) and the corrections cache."""
import difflib
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
C = HERE / 'corrections'
base = (HERE / 'baseline/longpaper/long_paper.md').read_text()
prev = (HERE / 'preview/longpaper/long_paper.md').read_text()
labels = json.loads((HERE / 'preview/longpaper/labels.json').read_text())


def sections(md):
    parts = re.split(r'(?=^<a id="[^"]+"></a>$)', md, flags=re.M)
    out = {}
    for p in parts:
        m = re.match(r'<a id="([^"]+)"></a>', p)
        out[m.group(1) if m else '_head'] = p
    return out


def norm(s):
    return re.sub(r'\s+', ' ', s).strip()


bs, ps = sections(base), sections(prev)
changed = {}
for k in ps:
    if bs.get(k) != ps[k]:
        sm = difflib.SequenceMatcher(None, bs.get(k, ''), ps[k], autojunk=False)
        rem = sum(i2 - i1 for t, i1, i2, j1, j2 in sm.get_opcodes() if t != 'equal')
        add = sum(j2 - j1 for t, i1, i2, j1, j2 in sm.get_opcodes() if t != 'equal')
        changed[k] = dict(len=len(ps[k]), removed=rem, added=add, frac=round(max(rem, add) / max(len(ps[k]), 1), 4))
missing_sections = [k for k in bs if k not in ps]

rows, problems, shown_where = [], [], {}
PN = norm(prev).replace('\\', '')
for d in sorted(C.iterdir()):
    if not (d / 'changes.json').is_file():
        continue
    ch = json.loads((d / 'changes.json').read_text())
    iss = json.loads((d / 'issues.json').read_text())
    orig = json.loads((d / 'original.json').read_text())
    corr = json.loads((d / 'corrected.json').read_text())
    covered = {n for e in ch['edits'] for n in e.get('issues') or []}
    unres = {u.get('issue'): u.get('why') for u in ch['unresolved']}
    ent = labels['entries'].get(ch['lean'])
    shown = iss['kind'] == 'unit' or bool(ent and ent['owner_unit'] == ch['unit'])
    shown_where[d.name] = 'section' if iss['kind'] == 'unit' else (f"long paper {ent['label']}" if shown else
                          ('not an appendix entry of the long paper' if not ent else f"copy not displayed (long paper shows the {ent['owner_unit']} copy)"))
    for n, i in enumerate(iss['issues'], 1):
        lit_before = any(i['fix_old'] in v for v in orig.values())
        # fix_old still present outside an occurrence of fix_new (fix_new often extends fix_old)
        lit_after = any(v.count(i['fix_old']) > v.count(i['fix_new']) * i['fix_new'].count(i['fix_old']) for v in corr.values())
        new_lit = any(i['fix_new'] in v for v in corr.values())
        st = 'edited' if n in covered else ('unresolved' if n in unres else 'no edit: already correct (see notes)')
        if lit_after:
            problems.append((d.name, n, 'fix_old still present in corrected source'))
        rows.append(dict(key=d.name, issue=n, severity=i['severity'], status=st, fix_old_literal_before=lit_before,
                         fix_old_literal_after=lit_after, fix_new_literal=new_lit, unresolved_why=unres.get(n)))
    # every edit's replacement appears in the preview section (after label rewriting: compare a normalized core)
    for e in ch['edits'] if shown else []:
        if e['field'] == 'editor_precise_statement':
            continue   # shown only when the body has no own statement head
        frags = [f.strip() for f in re.split(r'\*+|\[[^\]]*\]\([^)]*\)|\b(?:Theorem|Lemma|Proposition|Definition|Corollary|Claim)\s+[\w.]+|_|\\', norm(e['new'])) if len(f.strip()) >= 15]
        if frags and not any(f[:40] in PN for f in frags):
            problems.append((d.name, 'edit', 'replacement not found in preview: ' + frags[0][:60]))

out = dict(shown_where=shown_where, sections_changed=len(changed), sections=changed, missing_sections=missing_sections, issues=rows, problems=problems)
(HERE / 'verify.json').write_text(json.dumps(out, ensure_ascii=False, indent=1))
import collections
print('sections changed', len(changed), '| max frac', max((v['frac'] for v in changed.values()), default=0),
      '| total chars added', sum(v['added'] for v in changed.values()), 'removed', sum(v['removed'] for v in changed.values()))
print('issue status', collections.Counter(r['status'] for r in rows))
print('problems', len(problems))
for p in problems[:40]:
    print('  ', p)
