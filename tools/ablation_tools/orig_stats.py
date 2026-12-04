"""Per-unit statistics of the original Lean pass (read-only on runs/)."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import REPO, WORK  # machine paths: py/rhpaths.py
import csv, json, re, sys
from datetime import datetime
from pathlib import Path
RW = WORK
LAB = json.load(open(RW / 'longpaper/labels.json'))['units']
TIER = {x['number']: x['tier'] for x in json.load(open(RW / 'journal_pilot/out/tier_all.json'))['units']}

def ts(s):
    return datetime.fromisoformat(s)

def stats(run, u):
    d = REPO / 'runs' / run / 'units' / u
    ev = [json.loads(l) for l in open(d / 'events.jsonl')]
    st = json.load(open(d / 'state.json'))
    lp = [e for e in ev if e.get('role') == 'lean_prover']
    starts = [e for e in lp if e.get('action') == 'start']
    first = ts(starts[0]['time']) if starts else None
    # end: the last verify compile of the first Lean pass = the first 'additions' or 'checkpoint' to lean_editor/close
    end = None
    for e in ev:
        if first and ts(e['time']) >= first and e.get('action') == 'additions':
            end = ts(e['time']); break
    if end is None:
        comp = [e for e in ev if e.get('action') == 'compile' and first and ts(e['time']) >= first and e.get('check') == 'reconstructed']
        end = ts(comp[0]['time']) if comp else None
    window = [e for e in ev if first and end and first <= ts(e['time']) <= end]
    nav = [e for e in window if e.get('action') == 'nav' and e.get('role') == 'lean_prover']
    ncp = sum(1 for e in nav if (e.get('args') or [''])[0] in ('check', 'patch'))
    tok = {}
    for e in window:
        if e.get('role') == 'lean_prover':
            for k, v in (e.get('tokens') or {}).items():
                if isinstance(v, (int, float)): tok[k] = tok.get(k, 0) + v
    rounds = sorted({e.get('round') for e in window if e.get('role') == 'lean_prover'})
    gaps = sorted({e.get('name') for e in window if e.get('action') == 'plan_gap'})
    calls = sorted(int(m.group(1)) for p in d.glob('call-*-lean_prover-0.json') if (m := re.match(r'call-(\d+)-', p.name)))
    return dict(unit=u, run=run, tier=TIER.get(LAB.get(u, {}).get('display_number'), '?'),
                wall_min=round((end - first).total_seconds() / 60, 1) if first and end else None,
                nav=len(nav), check_patch=ncp, input_tokens=tok.get('input_tokens', 0), output_tokens=tok.get('output_tokens', 0),
                reasoning_tokens=tok.get('reasoning_output_tokens', 0), lean_calls=len(calls), escalated_final=bool(st.get('escalated')),
                plan_gaps=len(gaps), outcome=st.get('outcome'), final_patch=st.get('final_patch'))

if __name__ == '__main__':
    rows = list(csv.DictReader(open(RW / 'leandiff/per_unit.csv')))
    out = []
    for r in rows:
        try:
            s = stats(r['run'], r['unit']); s['rec_lines'] = int(r['rec_lines'] or 0); out.append(s)
        except Exception as e:
            print('ERR', r['unit'], e, file=sys.stderr)
    json.dump(out, open('orig_all.json', 'w'), indent=1)
    print(len(out))
