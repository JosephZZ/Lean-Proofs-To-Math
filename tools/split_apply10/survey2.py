import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json, sys
from pathlib import Path
W = WORK
sys.path.insert(0, str(W / 'longpaper')); sys.path.insert(0, str(W / 'split_apply7'))
import loop as L
B = L.B
sv = json.load(open('survey.json'))
rep = {r['key']: r for r in json.load(open(W / 'split_apply8/stmt_report.json'))}
bad = [(k, i) for k, r in sv.items() if not k.startswith('P__') for i, w in enumerate(r['issues']) if not w['plan_precise_fixed']]
print('unit issues not in plan precise', bad)
sizes = []
for k, r in sv.items():
    u = r['unit']; d, pl, app, paper, s = B.load(u)
    ed = ((s.get('closing') or {}).get('confirmed') or {}).get('editor') or (s.get('confirmed') or {}).get('editor') or {}
    if not k.startswith('P__'):
        sizes.append((len(paper), k, ed.get('precise_statement') == pl['precise_statement']))
    else:
        a = {x['name']: x for x in app}[rep[k]['lean']]
        sizes.append((len(a.get('statement', '')) + len(a.get('proof', '')), k, None))
sizes.sort(); print(sizes[:3], sizes[-8:], sum(s[0] for s in sizes))
print('editor==plan', sum(1 for s in sizes if s[2]), 'differs', [s[1] for s in sizes if s[2] is False][:50])
