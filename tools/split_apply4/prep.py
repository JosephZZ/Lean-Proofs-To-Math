"""Candidates for promotion: confirmed misses + contested with judge lemma_kind substantive whose lemma is in the unit's own appendix."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json, re, sys, collections
sys.path.insert(0, f'{WORK}/summarytest_nolemma')
import build_nl as B
NL = f'{WORK}/summarytest_nolemma'
r = json.load(open(NL + '/results.json'))
L = json.load(open(f'{WORK}/longpaper/labels.json'))
unit_names = {n for n, u in B._c.execute('select name, unit from unit_names') if u in L['units']}
for u, rec in B._c.execute('select id, record from units'):
    if u in L['units']: unit_names |= set(json.loads(rec).get('theorems') or [])
# global level as in build_named
lev = collections.defaultdict(int)
for u in B.LIVE:
    for e in B.load(u)[2]: lev[e['name']] = max(lev[e['name']], e['level'])
out = []
for m in r['misses']:
    conf = m['lemma_kind'] == 'substantive' and m['decider_class'] == 'a'
    if not conf and m['lemma_kind'] != 'substantive': continue
    txt = m['lemma'] or ''
    app = {e['name']: e for e in B.load(m['unit'])[2]}
    found = sorted([(txt.find(n), n) for n in app if re.search(r'(?<![\w.])' + re.escape(n) + r'(?![\w.])', txt)])
    names = [n for _, n in found]
    prim = names[:1] + [n for n in names[1:] if 'together with ' + n in txt]
    out.append(dict(unit=m['unit'], confirmed=conf, lemma_text=txt, decider_class=m['decider_class'], step=m['step'], why=m['why'],
                    names=[dict(name=n, level=app[n]['level'], global_level=lev[n], unit_name=n in unit_names, statement=app[n]['statement']) for n in prim],
                    other_mentioned=names[len(prim):]))
json.dump(out, open('work/candidates.json', 'w'), ensure_ascii=False, indent=1)
for o in out: print(o['unit'], o['confirmed'], [(n['name'], n['level'], n['global_level'], n['unit_name']) for n in o['names']], o['other_mentioned'])
