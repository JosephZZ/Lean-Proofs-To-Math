"""Survey: where each confirmed fix_old occurs in source texts (read-only)."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json, sys, sqlite3
from pathlib import Path
W = WORK
sys.path.insert(0, str(W / 'split_apply8')); sys.path.insert(0, str(W / 'split_apply7'))
import stmt_check as S
L, B = S.L, S.L.B
rep = {r['key']: r for r in json.load(open(W / 'split_apply8/stmt_report.json'))}
its = {i['key']: i for i in S.items()}
c = sqlite3.connect(f'file:{B.R}/TR3/store.sqlite?mode=ro', uri=True)
def rec(u):
    r = c.execute('select record from units where id=?', (u,)).fetchone()
    return json.loads(r[0]) if r else {}
out = {}
for k, r in rep.items():
    if not r['confirmed']: continue
    it = its[k]; u = it.get('unit', k)
    d, pl, app, paper, s = B.load(u)
    ed = ((s.get('closing') or {}).get('confirmed') or {}).get('editor') or (s.get('confirmed') or {}).get('editor') or {}
    R = rec(u)
    row = {'unit': u, 'run': B.g[u], 'skeleton_only': u in B.SKELETON_ONLY, 'issues': []}
    for iss in r['confirmed']:
        o = iss['fix_old']
        where = {'english': o in it['english'], 'plan_precise_raw': o in pl['precise_statement'],
                 'plan_precise_fixed': o in L.fix(pl['precise_statement']),
                 'rec_precise': o in (R.get('precise_statement') or ''), 'rec_statement': o in (R.get('statement') or ''),
                 'editor_precise': o in (ed.get('precise_statement') or ''), 'paper': o in paper}
        if k.startswith('P__'):
            a = {x['name']: x for x in app}.get(it['lean'], {})
            where['app_stmt'] = o in (a.get('statement') or ''); where['app_proof'] = o in (a.get('proof') or '')
        row['issues'].append(where)
    out[k] = row
json.dump(out, open(W / 'split_apply10/survey.json', 'w'), indent=1)
import collections
cnt = collections.Counter()
for k, r in out.items():
    for w in r['issues']:
        for a, b in w.items(): cnt[a, b] += 1
print(sorted(cnt.items()))
print('skeleton', [k for k, r in out.items() if r['skeleton_only']])
print('units', len({r['unit'] for r in out.values()}))
