"""Run receiver (medium) + judge (high) on mat/r<ROUND> materials.  run_round.py ROUND units..."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, f'{WORK}/journal_pilot')
import pilot as P  # noqa
H = Path(f'{WORK}/nodefs_fix'); ROUND = int(sys.argv[1]); CUR = H / 'mat' / f'r{ROUND}'; OUT = H / f'r{ROUND}'

def run(u):
    rp = (CUR / f'{u}.receiver.prompt.md').read_text()
    rec = P.codex(OUT / f'{u}.receiver.json', rp,
                  lambda o: isinstance(o.get('skeleton'), str) and o['skeleton'].strip() and isinstance(o.get('unfilled'), list), 'medium')
    jp = (CUR / f'{u}.judge.prompt.md').read_text() + '# RECEIVER OUTPUT (skeleton + unfilled steps)\n\n```json\n' + json.dumps(rec, ensure_ascii=False, indent=1) + '\n```\n'
    gr = P.codex(OUT / f'{u}.judge.json', jp,
                 lambda o: o.get('verdict') in ('sufficient', 'partial', 'insufficient') and isinstance(o.get('missing_substantive'), list), 'high')
    print(u, gr['verdict'], flush=True)
    return dict(unit=u, verdict=gr['verdict'], missing=gr['missing_substantive'])

with ThreadPoolExecutor(6) as ex:
    res = list(ex.map(run, sys.argv[2:]))
(H / f'summary_r{ROUND}.json').write_text(json.dumps(res, ensure_ascii=False, indent=1))
from collections import Counter
print('round', ROUND, Counter(r['verdict'] for r in res), flush=True)
