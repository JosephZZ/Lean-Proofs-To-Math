import json, re
from pathlib import Path
H = Path(__file__).resolve().parent
sel = json.loads((H/'selection.json').read_text())
def sentences(t): return len([x for x in re.split(r'(?<=[.!?])\s+(?=[A-Z\[(])', t.strip()) if x.strip()])
out = {}
for u in sel:
    ks = sorted(int(p.parent.parent.name[1:]) for p in H.glob(f'r*/state/{u}.json'))
    k = ks[-1]
    st = json.loads((H/f'r{k}/state/{u}.json').read_text())
    j = H/f'r{k}/judge/{u}.json'
    v = json.loads(j.read_text())['verdict'] if j.exists() else 'untested'
    out[u] = dict(st, round=k, verdict=v)
(H/'final.json').write_text(json.dumps(out, ensure_ascii=False, indent=1))
w = sorted(len(o['core_idea'].split()) for o in out.values()); s = [sentences(o['core_idea']) for o in out.values()]
import collections
print(len(out), collections.Counter(o['verdict'] for o in out.values()), 'words median', w[len(w)//2], 'max', w[-1], 'sentences', collections.Counter(s))
