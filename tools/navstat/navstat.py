import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import REPO  # machine paths: py/rhpaths.py
import json,glob,collections,re,os
R=f'{REPO}/runs'
role_cmd=collections.defaultdict(collections.Counter)
ex={}
for f in glob.glob(R+'/TR*/units/*/nav-*.json'):
    ud=os.path.dirname(f); m=re.match(r'nav-(\d+)-(\d+)\.json',os.path.basename(f))
    if not m: continue
    calls=glob.glob(f'{ud}/call-{m.group(1)}-*-{m.group(2)}.json')
    role=re.sub(r'call-\d+-(.*)-\d+\.json',r'\1',os.path.basename(calls[0])) if calls else '?'
    try: d=json.load(open(f))
    except Exception: continue
    for c in d:
        a=c.get('args') or []
        if a:
            role_cmd[role][a[0]]+=1
            if a[0] in ('unit','door','path','lib') and a[0] not in ex: ex[a[0]]=(a, str(c.get('output') or '')[:400])
for r,c in role_cmd.items(): print(r, sum(c.values()), c.most_common(8))
for k,v in ex.items(): print('---',k,v)
