"""Summarise a LIB run (or a subset): outcome, prover additions, findings/proposals, tokens, wall time per entry.
usage: report.py RUN [UNIT ...]  → JSON lines per unit on stdout, totals on stderr"""
import collections, datetime, json, sys
from pathlib import Path
run = Path(__file__).resolve().parents[2] / 'runs' / sys.argv[1]
entries = {e['unit']: e for e in json.loads((run / 'entries.json').read_text())['units']}
units = sys.argv[2:] or [u for u, e in entries.items() if e['enabled']]
t = lambda x: datetime.datetime.fromisoformat(x)
total = collections.Counter()
for uid in units:
    d = run / 'units' / uid
    s = json.loads((d / 'state.json').read_text())
    ev = [json.loads(l) for l in open(d / 'events.jsonl')] if (d / 'events.jsonl').exists() else []
    tok = collections.Counter()
    for e in ev:
        if e.get('action') == 'result':
            for k, v in (e.get('tokens') or {}).items():
                if isinstance(v, (int, float)):
                    tok[f"{e['role']}:{k}"] += v
    rep = s.get('report') or {}
    mr = rep.get('model_report') or {}
    add = s.get('additions') or {}
    row = dict(unit=uid, name=entries[uid]['name'], level=entries[uid]['level'], stage=s['stage'],
               outcome=s.get('outcome'), escalated=bool(s.get('escalated')),
               sorries=rep.get('sorries'), errors=len(rep.get('errors') or []),
               fidelity_ok=not ((rep.get('fidelity_result') or {}).get('errors') or (rep.get('fidelity_result') or {}).get('sorries')),
               lean_details=len(add.get('lean_details') or []), math_steps=len(add.get('math_steps') or []),
               proposals=mr.get('proposals') or [], findings=mr.get('findings') or [], stuck=mr.get('stuck', ''),
               hours=round((t(ev[-1]['time']) - t(ev[0]['time'])).total_seconds() / 3600, 2) if ev else None,
               tokens=dict(tok))
    total[(row['stage'], row['outcome'])] += 1
    print(json.dumps(row, ensure_ascii=False))
print(dict(total), file=sys.stderr)
