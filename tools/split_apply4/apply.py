"""Merge work/core_<tag>/*.json and work/promote_<tag>.json into overlay.json (idempotent; keeps the original core idea as 'old').
Then regenerate changes.json and CHANGES.md from the overlay. Usage: apply.py TAG [TAG ...]"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json, os, glob, sys, shutil, time, re
sys.path.insert(0, f'{WORK}/summarytest_nolemma')
D = f'{WORK}/split_apply4'
OVP = f'{D}/overlay.json'
OV = json.load(open(OVP)) if os.path.exists(OVP) else dict(core_idea={}, promote={}, prop_names={})
if os.path.exists(OVP): shutil.copy(OVP, f'{D}/backup/overlay.{int(time.time())}.json')
for tag in sys.argv[1:]:
    pr = json.load(open(f'{D}/work/promote_{tag}.json')) if os.path.exists(f'{D}/work/promote_{tag}.json') else {}
    for f in sorted(glob.glob(f'{D}/work/core_{tag}/*.json')):
        d = json.load(open(f)); u = d['unit']
        prev = OV['core_idea'].get(u)
        OV['core_idea'][u] = dict(old=prev['old'] if prev else d['old'], new=d['new'], round=tag,
                                  history=(prev.get('history', []) + [prev['new']]) if prev else [])
        for n, nm in (d.get('names') or {}).items():
            n = n.strip().strip('[]')
            OV['prop_names'].setdefault(n, nm)
            if n in pr:
                p = OV['promote'].setdefault(n, dict(units=[], round=tag))
                p['name'] = OV['prop_names'][n]; p['units'] = sorted(set(p['units']) | set(pr[n]))
json.dump(OV, open(OVP, 'w'), ensure_ascii=False, indent=1)
# changes
import build_nl as B
lev = {}
for u in B.LIVE:
    for e in json.load(open(f"{B.R}/{B.g[u]}/units/{u}/appendix.json")) if os.path.exists(f"{B.R}/{B.g[u]}/units/{u}/appendix.json") else []:
        lev.setdefault(e['name'], set()).add(e['level'])
UN = B.unit_names()
ch = []
for u, c in sorted(OV['core_idea'].items(), key=lambda x: [int(t) for t in x[0][1:].split('.')]):
    names = [n for n in OV['prop_names'] if re.search(r'\[' + re.escape(n) + r'\]', c['new'])]
    props = [dict(lean=n, proposition=OV['prop_names'][n], classification=('lemma -> proposition (promoted)' if n in OV['promote'] and u in OV['promote'][n]['units']
              else 'theorem of another unit (cited)' if n in UN else 'already a named proposition (level 2)' if 2 in lev.get(n, ()) else 'promoted elsewhere' if n in OV['promote'] else 'unchanged'),
              old_levels=sorted(lev.get(n, ()))) for n in names]
    ch.append(dict(unit=u, round=c['round'], propositions=props, old_core_idea=c['old'], new_core_idea=c['new']))
json.dump(dict(overlay=OVP, promoted=OV['promote'], changes=ch), open(f'{D}/changes.json', 'w'), ensure_ascii=False, indent=1)
L = ['# split_apply4: naming-test fixes (no-lemma receiver check)', '',
     'Source: `summarytest_nolemma/REPORT.md` (60 sufficient / 53 partial). Every change lives in the overlay `split_apply4/overlay.json`, '
     'read by `summarytest_nolemma/build_nl.py`, `reader/app/build_reader.py` (summary used by the agents), `named/build_named.py` and '
     '`longpaper/assemble_final.py`. No unit state, store, paper, theorem statement, proof text or Lean file was edited. '
     'Original builder scripts and outputs are in `split_apply4/backup/`; reverting = deleting overlay.json (or restoring the backups) and rebuilding.', '',
     f"Promoted lemmas (appendix level 1, or level 0 for two cited results the check found substantive) -> named propositions (level 2): {len(OV['promote'])}. "
     f"Core ideas rewritten: {len(ch)}.", '',
     'Columns: unit, Lean name, proposition name, classification change; then old and new core idea.', '']
for c in ch:
    L.append(f"### Unit {c['unit']} (round {c['round']})"); L.append('')
    for p in c['propositions']:
        L.append(f"- `{p['lean']}` — proposition name: *{p['proposition']}* — {p['classification']} (appendix levels before: {p['old_levels']})")
    if not c['propositions']: L.append('- (no proposition named; core idea sharpened)')
    L += ['', f"Old core idea: {c['old_core_idea']}", '', f"New core idea: {c['new_core_idea']}", '']
open(f'{D}/CHANGES.md', 'w').write('\n'.join(L) + '\n')
print(len(ch), 'units;', len(OV['promote']), 'promoted')
