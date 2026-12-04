"""Final state for all 113 units: newest passing result over v13 -> v14 -> v15."""
import json, re, collections
from pathlib import Path
H = Path(__file__).resolve().parent
W = H.parent
def sentences(t): return len([x for x in re.split(r'(?<=[.!?])\s+(?=[A-Z\[(])', t.strip()) if x.strip()])
out = {}
for v in ('split_apply13', 'split_apply14', 'split_apply15/try1', 'split_apply15'):
    d = W / v
    units = {p.stem for p in d.glob('r*/state/*.json')}
    for u in units:
        ks = sorted(int(p.parent.parent.name[1:]) for p in d.glob(f'r*/state/{u}.json'))
        for k in reversed(ks):  # newest tested round
            j = d / f'r{k}/judge/{u}.json'
            if j.exists():
                st = json.loads((d / f'r{k}/state/{u}.json').read_text())
                out[u] = dict(st, verdict=json.loads(j.read_text())['verdict'], source=f'{v}/r{k}')
                break
(H / 'final.json').write_text(json.dumps(out, ensure_ascii=False, indent=1))
w = sorted(len(o['core_idea'].split()) for o in out.values())
print(len(out), collections.Counter(o['verdict'] for o in out.values()), 'words median', w[len(w)//2], 'max', w[-1],
      'sentences', collections.Counter(sentences(o['core_idea']) for o in out.values()))
promos = {p['lean_name'] for o in out.values() for p in o['promotions']}
print('promotions', len(promos))
