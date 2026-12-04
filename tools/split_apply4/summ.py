"""Summarise a receiver-check round dir: verdicts and missing steps. Usage: summ.py DIR [units...]"""
import json, os, sys, glob, collections
D = sys.argv[1]
rows = {}
for f in glob.glob(f'{D}/raw/*.result.json'):
    r = json.load(open(f)); j = r['judge']; u = r['unit']
    dec = {g['gap']: g for g in r['gaps']}; gi = 0; ms = []
    for m in j.get('missing_substantive') or []:
        cls = None
        if m.get('cause') == 'summary_gap': gi += 1; cls = ((dec.get(f'G{gi}') or {}).get('decision') or {}).get('class')
        ms.append(dict(step=m.get('step'), cause=m.get('cause'), lemma=m.get('appendix_lemma'), kind=m.get('lemma_kind'), cls=cls,
                       fix=((dec.get(f'G{gi}') or {}).get('decision') or {}).get('fix') if cls else None, why=m.get('why_substantive')))
    rows[u] = dict(verdict=j.get('verdict'), missing=ms)
json.dump(rows, open(f'{D}/summary.json', 'w'), ensure_ascii=False, indent=1)
print(len(rows), collections.Counter(v['verdict'] for v in rows.values()))
if '-v' in sys.argv:
    for u, v in sorted(rows.items()):
        if v['verdict'] != 'sufficient':
            print(u, v['verdict'])
            for m in v['missing']: print('   ', m['cause'], m['cls'], m['kind'], '|', m['lemma'], '|', (m['step'] or '')[:160])
