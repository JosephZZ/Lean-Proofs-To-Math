#!/usr/bin/env python3
"""Second revision for cards still flagged after build_cards.py (``_meta.final_flagged`` non-empty).

For each such card: one more Opus revision against the unit's paper (checker notes from the last check),
then a fresh check. Fields still flagged after that are LEFT OUT (set to null, listed in _meta.dropped).
The previous card is kept in cards_prev/<unit>.json. Idempotent: a card with _meta.refix set is skipped
unless --force. Read-only on the method repo.
"""
import argparse, concurrent.futures as cf, json, os, shutil, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_cards as B

OUT = B.OUT


def refix(units, u):
    card = json.load(open(f'{OUT}/cards/{u}.json'))
    chk = json.load(open(f'{OUT}/checks/{u}.json'))
    last = chk.get('check3') or chk.get('check2') or chk['check1']
    flagged = card['_meta']['final_flagged']
    ctx = B.context(units, u)
    inputs = B.render_inputs(ctx)
    notes = {f: last['fields'].get(f) for f in flagged}
    body = {k: card.get(k) for k in B.KEYS}
    rp = (open(f'{OUT}/prompts/revise.md').read()
          + '\nTHIS IS THE SECOND REVISION. If a flagged claim cannot be backed verbatim by the paper, weaken it to what the paper says or remove that claim from the field.\n\n'
          + open(f'{OUT}/prompts/writer.md').read() + inputs
          + '\n\n===== YOUR CARD =====\n' + json.dumps(body, ensure_ascii=False, indent=1)
          + '\n\n===== CHECKER VERDICTS (flagged fields) =====\n' + json.dumps(notes, ensure_ascii=False, indent=1)
          + '\n\n===== AUTOMATIC LINT ISSUES =====\n' + ('\n'.join(card['_meta'].get('final_lint') or []) or 'none'))
    rev, raw_r = B.call(rp, f'{u}.revise2')
    rev['unit'] = u
    # only flagged fields (and evidence) may change
    new = dict(body)
    for f in flagged + ['evidence']:
        if f in rev:
            new[f] = rev[f]
    l3 = B.lint(new, ctx)
    chk3, raw_c = B.check(ctx, new, f'{u}.recheck3')
    still = [f for f in chk3['_flagged'] if f in flagged or f == 'evidence' or f not in (last.get('_flagged') or [])]
    dropped = []
    for f in chk3['_flagged']:
        if f in ('evidence',):
            continue
        if f in ('title', 'one_sentence'):   # keep a headline; record as flagged
            continue
        if f not in flagged:                 # unchanged field, supported by the previous check: contested, kept
            continue
        new[f] = None
        dropped.append(f)
        if isinstance(new.get('evidence'), dict):
            new['evidence'].pop(f, None)
    shutil.copy(f'{OUT}/cards/{u}.json', f'{OUT}/cards_prev/{u}.json')
    meta = dict(card['_meta'])
    meta.update(refix=time.strftime('%Y-%m-%dT%H:%M:%S'), refix_flagged_before=flagged,
                refix_flagged_after=chk3['_flagged'], dropped=dropped, refix_lint=l3,
                final_flagged=[f for f in chk3['_flagged'] if f not in dropped],
                contested=[f for f in chk3['_flagged'] if f not in flagged and f != 'evidence'],
                cost_usd=round(meta.get('cost_usd', 0) + (raw_r.get('cost') or 0) + (raw_c.get('cost') or 0), 3))
    new['_meta'] = meta
    chk['check3'] = chk3
    chk['lint3'] = l3
    json.dump(chk, open(f'{OUT}/checks/{u}.json', 'w'), ensure_ascii=False, indent=1)
    json.dump(new, open(f'{OUT}/cards/{u}.json', 'w'), ensure_ascii=False, indent=1)
    return f'before {flagged} after {chk3["_flagged"]} dropped {dropped}'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--jobs', type=int, default=6)
    ap.add_argument('--units', nargs='*')
    ap.add_argument('--force', action='store_true')
    a = ap.parse_args()
    units = B.discover()
    todo = []
    for f in sorted(os.listdir(f'{OUT}/cards')):
        u = f[:-5]
        c = json.load(open(f'{OUT}/cards/{f}'))
        if a.units and u not in a.units:
            continue
        if c['_meta'].get('final_flagged') and (a.force or not c['_meta'].get('refix')):
            todo.append(u)
    print('to refix', len(todo), todo, flush=True)

    def job(u):
        try:
            return u, refix(units, u)
        except Exception as ex:
            return u, f'FAIL {ex}'[:400]
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        for u, msg in ex.map(job, todo):
            print(time.strftime('%H:%M:%S'), u, msg, flush=True)


if __name__ == '__main__':
    main()
