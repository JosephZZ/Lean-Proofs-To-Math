import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json, sys
from pathlib import Path
W = WORK
sys.path.insert(0, str(W / 'split_apply7'))
import loop as L
B = L.B
for i, f in enumerate(L.FIXES):
    o = f['old']; hits = []
    for u in B.LIVE:
        d, pl, app, paper, s = B.load(u)
        ed = ((s.get('closing') or {}).get('confirmed') or {}).get('editor') or (s.get('confirmed') or {}).get('editor') or {}
        if o in pl['precise_statement']: hits.append((u, 'precise'))
        if o in pl['statement']: hits.append((u, 'statement'))
        for c in pl.get('children') or []:
            if o in (c.get('precise_statement') or ''): hits.append((u, 'child:' + c['name']))
        if o in paper: hits.append((u, 'paper'))
        if o in (ed.get('precise_statement') or ''): hits.append((u, 'editor'))
        for a in app:
            if o in (a.get('statement') or ''): hits.append((u, 'app:' + a['name']))
            if o in (a.get('proof') or ''): hits.append((u, 'appproof:' + a['name']))
    print(i, f.get('unit_of_origin', '')[:60], '|', o[:50].replace('\n', ' '), hits)
