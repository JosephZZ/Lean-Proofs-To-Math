#!/usr/bin/env python3
"""Last step of rules v2: a card whose interpretive field is still not ok after revision + enforcement gets that
field replaced by the conservative grounded form (prompts/conservative_interp.md); one recheck. If the recheck still
finds a false claim, the field is set to null (no card keeps a claim judged false)."""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_cards as B
OUT = B.OUT
units = B.discover()
todo = [a for a in sys.argv[1:]] or [f[:-5] for f in sorted(os.listdir(f'{OUT}/checks_interp'))
                                      if not json.load(open(f'{OUT}/checks_interp/{f}'))['final_pass']]
for u in todo:
    rp = f'{OUT}/checks_interp/{u}.json'; rec = json.load(open(rp))
    last = rec.get('check_interp4') or rec.get('check_interp3') or rec.get('check_interp2') or rec['check_interp1']
    bad = [f for f in B.INTERP if (last.get(f) or {}).get('verdict') != 'ok']
    path = f'{OUT}/cards/{u}.json'; card = json.load(open(path))
    ctx = B.add_citing(units, B.context(units, u))
    todo_f = {f: dict(text=card.get(f), checker=last.get(f)) for f in bad}
    res, raw = B.call(open(f'{OUT}/prompts/conservative_interp.md').read() + B.render_inputs(ctx)
                      + '\n\n===== FIELDS TO REWRITE =====\n' + json.dumps(todo_f, ensure_ascii=False, indent=1),
                      f'{u}.v2.conservative')
    new = json.loads(json.dumps(card))
    for f in bad:
        if isinstance(res.get(f), str) and res[f].strip():
            new[f] = res[f].strip()
            g = (res.get('grounding') or {}).get(f)
            if isinstance(g, dict):
                new.setdefault('grounding', {})[f] = g
    chk, raw2 = B.check_interp(ctx, new, f'{u}.v2.conservative_recheck')
    ir = B.interp_record(chk)
    nulled = [f for f in B.INTERP if ir[f]['truth'] == 'false']
    for f in nulled:
        new[f] = None
    meta = new['_meta']
    meta.update(interp=ir, interp_final_pass=not chk['_flagged'], interp_conservative=bad, interp_nulled=nulled,
                cost_usd=round((meta.get('cost_usd') or 0) + (raw.get('cost') or 0) + (raw2.get('cost') or 0), 3))
    rec.update(conservative=bad, check_interp4=chk, final_pass=not chk['_flagged'], nulled=nulled,
               changed=sorted(set(rec.get('changed') or []) | set(bad)))
    B._dump(rec, rp); B._dump(new, path)
    print(time.strftime('%H:%M:%S'), u, 'rewrote', bad, 'final_ok', not chk['_flagged'],
          {f: (ir[f]['grounding'], ir[f]['truth']) for f in bad}, 'nulled', nulled, flush=True)
