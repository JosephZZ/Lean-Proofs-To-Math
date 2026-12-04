"""All 113 units, receiver test with no definitions: Definitions section removed and the instructions no longer mention
definitions. Same model/efforts as the final runs. Outputs out_all/<unit>.{receiver,judge}.json, summary_all.json."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json, re, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, f'{WORK}/journal_pilot')
import pilot as P  # noqa
W = WORK; H = W / 'nodefs_test'; OUT = H / 'out_all'
fin = json.loads((W / 'split_apply15/final.json').read_text())
DEF = re.compile(r'## Definitions \(meaning of objects\)\n.*?(?=\n## |\n# |\Z)', re.S)
REP = [(', and one-line meanings of the objects involved', ''),
       ('the precise statements of its **child units** (treat them all as already-proved lemmas).',
        'and the precise statements of its **child units** (treat them all as already-proved lemmas).'),
       ("together with its children's precise statements and the definitions (no library list", "together with its children's precise statements (no library list"),
       ('absent from the core idea/children/definitions', 'absent from the core idea/children'),
       ('core-idea phrase, child statement, definition, or a standard result', 'core-idea phrase, child statement, or a standard result')]

def src(u, kind): return (W / fin[u]['source'] / 'prompts' / f'{u}.{kind}.md').read_text()

def clean(t):
    t, n = DEF.subn('', t, count=1)
    for a, b in REP:
        t = t.replace(a, b)
    return t

def run(u):
    rp = clean(src(u, 'receiver'))
    (OUT / f'{u}.receiver.prompt.md').write_text(rp)
    rec = P.codex(OUT / f'{u}.receiver.json', rp,
                  lambda o: isinstance(o.get('skeleton'), str) and o['skeleton'].strip() and isinstance(o.get('unfilled'), list), 'medium')
    jp = src(u, 'judge')
    k = jp.index('# RECEIVER OUTPUT (skeleton + unfilled steps)')
    jp = clean(jp[:k]) + '# RECEIVER OUTPUT (skeleton + unfilled steps)\n\n```json\n' + json.dumps(rec, ensure_ascii=False, indent=1) + '\n```\n'
    (OUT / f'{u}.judge.prompt.md').write_text(jp)
    gr = P.codex(OUT / f'{u}.judge.json', jp,
                 lambda o: o.get('verdict') in ('sufficient', 'partial', 'insufficient') and isinstance(o.get('missing_substantive'), list), 'high')
    print(u, gr['verdict'], flush=True)
    return dict(unit=u, verdict=gr['verdict'], missing=gr['missing_substantive'])

OUT.mkdir(exist_ok=True)
with ThreadPoolExecutor(6) as ex:
    res = list(ex.map(run, sorted(fin)))
(H / 'summary_all.json').write_text(json.dumps(res, ensure_ascii=False, indent=1))
from collections import Counter
print(Counter(r['verdict'] for r in res))
