"""Ablation: receiver test with the Definitions section removed (everything else as in the final material).
Sample: root + the 5 units with the longest definition lists + 4 others (seeded). Same prompts, model and efforts as the
final runs (receiver medium, judge high, gpt-6.2-sol, read-only Codex). Outputs out/<unit>.{receiver,judge}.json, summary.json."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json, random, re, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, f'{WORK}/journal_pilot')
import pilot as P  # noqa
W = WORK; H = W / 'nodefs_test'; OUT = H / 'out'
fin = json.loads((W / 'split_apply15/final.json').read_text())

def src(u, kind): return (W / fin[u]['source'] / 'prompts' / f'{u}.{kind}.md').read_text()

def ndefs(u):
    d = src(u, 'receiver').split('## Definitions (meaning of objects)')[1]
    return len([l for l in d.splitlines() if l.startswith('- [')])

top = sorted(fin, key=ndefs, reverse=True)[:5]
rest = sorted(u for u in fin if u not in top and u != 'U0')
random.seed(7)
SAMPLE = ['U0'] + top + random.sample(rest, 4)

DEF = re.compile(r'## Definitions \(meaning of objects\)\n.*?(?=\n## |\n# |\Z)', re.S)

def strip(t):
    t2, n = DEF.subn('', t, count=1)
    assert n == 1
    return t2

def run(u):
    rp = strip(src(u, 'receiver'))
    rec = P.codex(OUT / f'{u}.receiver.json', rp,
                  lambda o: isinstance(o.get('skeleton'), str) and o['skeleton'].strip() and isinstance(o.get('unfilled'), list), 'medium')
    jp = src(u, 'judge')
    k = jp.index('# RECEIVER OUTPUT (skeleton + unfilled steps)')
    jp = strip(jp[:k]) + '# RECEIVER OUTPUT (skeleton + unfilled steps)\n\n```json\n' + json.dumps(rec, ensure_ascii=False, indent=1) + '\n```\n'
    gr = P.codex(OUT / f'{u}.judge.json', jp,
                 lambda o: o.get('verdict') in ('sufficient', 'partial', 'insufficient') and isinstance(o.get('missing_substantive'), list), 'high')
    return u, ndefs(u), gr['verdict'], [m if isinstance(m, str) else m.get('what') or m for m in gr['missing_substantive']]

with ThreadPoolExecutor(5) as ex:
    res = list(ex.map(run, SAMPLE))
for r in res: print(r[0], r[1], r[2], flush=True)
(H / 'summary.json').write_text(json.dumps([dict(unit=a, defs_removed=b, verdict=c, missing=d) for a, b, c, d in res], ensure_ascii=False, indent=1))
