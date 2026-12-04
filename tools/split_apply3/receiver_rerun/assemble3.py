"""split_apply3 rerun: regenerate artifacts/<UNIT>/ for the 5 rerun units (the whole earlier folder, including any older prev/, moved to prev/) and update
artifacts/summary_data.json rows and gaps for them. Read-only on runs."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[3] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json, os, shutil, sys
ST = f'{WORK}/summarytest'; OUT = ST + '/s5'; A = f'{WORK}/artifacts'
sys.path.insert(0, OUT)
import build_s3 as B
src = open(ST + '/s3/assemble.py').read()
# reuse the s3 renderers verbatim (summary_md, receiver_md, judge_md, wr)
ns = {'B': B, 'os': os, 'json': json}
for name in ('def summary_md', 'def receiver_md', 'def judge_md', 'def wr'):
    i = src.index(name); j = src.index('\ndef ', i + 1) if '\ndef ' in src[i + 1:] else len(src)
    j2 = src.find('\nrows, gaps', i); j = min(x for x in (j, j2) if x > i)
    exec(src[i:j], ns)
U = json.load(open(OUT + '/units.json'))
D = json.load(open(A + '/summary_data.json'))
todo = [m['unit'] for m in U['todo']]
for u in todo:
    d = f'{A}/{u}'
    if not os.path.exists(f'{d}/.split_apply3_moved'):
        tmp = f'{A}/.{u}.prev'
        shutil.copytree(d, tmp)
        for f in os.listdir(d):
            p = f'{d}/{f}'
            shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
        shutil.move(tmp, f'{d}/prev')
        open(f'{d}/.split_apply3_moved', 'w').write('earlier folder moved to prev/ by split_apply3\n')
    r = json.load(open(f'{OUT}/raw/{u}.result.json'))
    src_ = f'summarytest/s5/raw/{u}.result.json (rerun after split_apply3; earlier rounds in s5/raw/round*/)'
    leaf = not B.load(u)[1]['children']
    ns['wr'](f'{d}/summary.md', ns['summary_md'](u))
    ns['wr'](f'{d}/receiver_sketch.md', ns['receiver_md'](u, r['receiver'], src_))
    ns['wr'](f'{d}/judge.md', ns['judge_md'](u, r['judge'], src_))
    gl = []
    for gp in r['gaps']:
        dec = gp['decision']
        gl.append(dict(unit=u, leaf=leaf, gap=gp['gap'], step=gp['step'].get('step'), where=gp['step'].get('where_in_outline'),
                       cls=dec.get('class'), naming=dec.get('naming'), statement=dec.get('statement'), fix=dec.get('fix'),
                       reason=dec.get('reason'), opus=gp['judge_opus'].get('class'), sonnet=gp['judge_sonnet'].get('class'),
                       lean_size=gp['lean_size'], method='simplified (2 judges + 1 decider)', run='split_apply3 rerun'))
    if not r['gaps'] and os.path.exists(f'{d}/decision.json'):
        os.remove(f'{d}/decision.json')
    if r['gaps']:
        json.dump(dict(unit=u, method='METHOD 3.2.3 simplified: judges Opus + Sonnet locate/classify, one Opus decider with Lean size',
                       gaps=r['gaps']), open(f'{d}/decision.json', 'w'), ensure_ascii=False, indent=1)
    row = next(x for x in D['rows'] if x['unit'] == u)
    row.update(prev_verdict=row.get('verdict'), prev_gaps=[g['gap'] + ':' + str(g['cls']) for g in row['gaps']],
               source='rerun after split_apply3', verdict=r['judge'].get('verdict'), gaps=gl,
               n_recv_fail=sum(m.get('cause') == 'receiver_failure' for m in r['judge'].get('missing_substantive') or []))
    D['gaps'] = [g for g in D['gaps'] if g['unit'] != u] + gl
json.dump(D, open(A + '/summary_data.json', 'w'), ensure_ascii=False, indent=1)
import collections
print(collections.Counter(r['verdict'] for r in D['rows']), len(D['rows']), collections.Counter(g['cls'] for g in D['gaps']))
