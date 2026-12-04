import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import re,json
from pathlib import Path
H=Path(f'{WORK}/nodefs_fix')
ch=json.load(open(H/'changes.json'))
A=sorted({c['unit'] for c in ch if c['fix_type']=='A'})
out={}
for u in A:
    t=(H/'final'/f'{u}.receiver.prompt.md').read_text()
    out[u]=re.search(r'## Core idea\n(.*?)(?=\n## )',t,re.S).group(1).strip()
(H/'core_overlay.json').write_text(json.dumps(out,ensure_ascii=False,indent=1))
print(len(out))
