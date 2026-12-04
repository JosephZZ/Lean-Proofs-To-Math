"""Final overlay from split_apply15/final.json (same schema as split_apply4/overlay.json).
core_idea: every unit whose final summary differs from the published one.
promote: published promotions + final promotions of level >= 1 (cited literature, level 0, is never a proposition).
prop_names: published names, plus names of new promotions."""
import json, sys
from pathlib import Path
W = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(W / 'summarytest_nolemma')); import build_nl as B
old = json.loads((W / 'split_apply11/overlay.published.json').read_text())
B.OV = old  # published core ideas, whatever overlay is installed
F = json.loads((W / 'split_apply15/final.json').read_text())
level = {}
for u in B.LIVE:
    for a in B.material_app(u):
        level[a['name']] = max(level.get(a['name'], 0), a['level'])
ov = {'core_idea': {}, 'promote': dict(old['promote']), 'prop_names': dict(old['prop_names'])}
skipped = []
for u, r in F.items():
    pub = B.load(u)[1]['core_idea']   # B reads split_apply4 overlay -> published core idea
    if ' '.join(r['core_idea'].split()) != ' '.join(pub.split()):
        ov['core_idea'][u] = {'old': pub, 'new': r['core_idea'], 'round': 'final', 'passed': r['verdict'] == 'sufficient'}
    for p in r['promotions']:
        n = p['lean_name']
        if level.get(n, 0) < 1:
            skipped.append(n); continue
        e = ov['promote'].setdefault(n, {'units': [], 'round': 'final', 'name': p['name']})
        if u not in e['units']: e['units'].append(u)
        ov['prop_names'].setdefault(n, p['name'])
json.dump(ov, open(W / 'split_apply11/overlay.json', 'w'), ensure_ascii=False, indent=1)
print('core ideas changed', len(ov['core_idea']), '| promotions', len(old['promote']), '->', len(ov['promote']),
      '| cited (level 0) kept out', len(set(skipped)))
