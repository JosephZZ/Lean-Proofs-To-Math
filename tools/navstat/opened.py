import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import REPO  # machine paths: py/rhpaths.py
import json,glob,collections,re,os,statistics as st
R=f'{REPO}/runs'
OPEN={'stmt','def','proof','lib','uses','usedby','unit','unfold','path'}
per=collections.defaultdict(lambda: collections.defaultdict(set)); calls=collections.defaultdict(collections.Counter)
for f in glob.glob(R+'/TR*/units/*/nav-*.json'):
    ud=os.path.dirname(f); u=ud.split('/')[-1]; run=ud.split('/')[-3]
    m=re.match(r'nav-(\d+)-(\d+)\.json',os.path.basename(f))
    if not m: continue
    cs=glob.glob(f'{ud}/call-{m.group(1)}-*-{m.group(2)}.json')
    role=re.sub(r'call-\d+-(.*)-\d+\.json',r'\1',os.path.basename(cs[0])) if cs else '?'
    try: d=json.load(open(f))
    except Exception: continue
    for c in d:
        a=c.get('args') or []
        if a and a[0] in OPEN:
            calls[(run,u)][role]+=1
            for n in a[1:]: per[(run,u)][role].add(n)
def med(xs): return st.median(xs) if xs else 0
for role in ['splitter','editor','plan_review','lean_prover']:
    xs=[len(v[role]) for v in per.values() if role in v]; cs=[calls[k][role] for k in per if role in per[k]]
    print(role,'units',len(xs),'distinct decls opened median',med(xs),'max',max(xs) if xs else 0,'| lookup calls median',med(cs))
allx=[len(set().union(*v.values())) for v in per.values()]
print('all roles distinct per unit median',med(allx),'max',max(allx),'units',len(allx))
