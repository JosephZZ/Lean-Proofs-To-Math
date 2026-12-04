"""Before/after of every plan field and paper changed by split_apply2 (backup vs current) -> work/diffs.txt."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import REPO, WORK  # machine paths: py/rhpaths.py
import json, difflib
B = f'{WORK}/split_apply2/backup'; R = f'{REPO}/runs'
UNITS = {'U0.3.3.3.1.3.1.1': 'TR2', 'U0.5.3.1.7.1': 'TR3', 'U0.4.1.1.1': 'TR2', 'U0.4.1.1.1.5.4': 'TR3',
         'U0.5.1.3.2.1': 'TR2', 'U0.5.1.3.2.2.2.2.3': 'TR2', 'U0.5.4.1.1.1.1': 'TR3'}
out = []
for u, r in UNITS.items():
    a = json.load(open(f'{B}/{r}/units/{u}/state.json')); b = json.load(open(f'{R}/{r}/units/{u}/state.json'))
    pa, pb = a['confirmed']['plan'], b['confirmed']['plan']
    for k in ('core_idea', 'proof_outline'):
        if pa[k] != pb[k]:
            out.append(f'==== {u} ({r}) plan.{k}\n--- before\n{pa[k]}\n+++ after\n{pb[k]}\n')
    for ca, cb in zip(pa['children'], pb['children']):
        if ca != cb:
            out.append(f'==== {u} ({r}) child {ca["name"]} precise_statement\n--- before\n{ca["precise_statement"]}\n+++ after\n{cb["precise_statement"]}\n')
    xa, xb = open(f'{B}/{r}/units/{u}/paper.md').read(), open(f'{R}/{r}/units/{u}/paper.md').read()
    if xa != xb:
        d = difflib.unified_diff(xa.splitlines(), xb.splitlines(), 'before', 'after', lineterm='', n=0)
        out.append(f'==== {u} ({r}) paper.md\n' + '\n'.join(d) + '\n')
open(f'{WORK}/split_apply2/work/diffs.txt', 'w').write('\n'.join(out))
print(len(out))
