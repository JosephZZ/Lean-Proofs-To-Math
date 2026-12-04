import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import re,sys,json
sys.path.insert(0,f'{WORK}/reader/app')
import build_reader as B
from pathlib import Path
F=Path(f'{WORK}/nodefs_fix/final')
ch=json.load(open(f'{WORK}/nodefs_fix/changes.json'))
A={c['unit'] for c in ch if c['fix_type']=='A'}
def core(u):
    t=(F/f'{u}.receiver.prompt.md').read_text()
    return re.search(r'## Core idea\n(.*?)(?=\n## )',t,re.S).group(1).strip()
diff=[];bad=[]
for f in F.glob('*.receiver.prompt.md'):
    u=f.name[:-len('.receiver.prompt.md')]
    a=(B.agent_core(u) or '').strip(); b=core(u)
    if ' '.join(a.split())!=' '.join(b.split()):
        diff.append(u)
print(len(diff),sorted(set(diff)-A),sorted(A-set(diff)))
