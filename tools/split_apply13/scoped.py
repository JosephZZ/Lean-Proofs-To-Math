"""Statement-scoped Lean fixes: each confirmed fix rewrites only its own item's statement (unit precise statement or
proposition statement); materials then swap the whole original statement for the corrected one wherever it appears."""
import json, sys
from pathlib import Path
W = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(W / 'split_apply8'))
import stmt_check as S  # noqa
L = S.L
V7FIX = L.FIXES  # split_apply7/fixes.json (long, unit-specific substrings; applied as in v7)
REPORT = {r['key']: r for r in json.loads((W / 'split_apply8/stmt_report.json').read_text())}
EXTRA = json.loads((W / 'split_apply9/fixes_extra.json').read_text())['fixes']


def table():
    pairs, miss = {}, []
    for it in S.items():
        new = it['english']
        for c in REPORT.get(it['key'], {}).get('confirmed', []):
            if c.get('applies'):
                if c['fix_old'] in new:
                    new = new.replace(c['fix_old'], c['fix_new'], 1)
                else:
                    miss.append((it['key'], c['fix_old'][:60]))
        for f in EXTRA:
            if f['old'] in new:
                new = new.replace(f['old'], f['new'])
        if new != it['english']:
            pairs[it['english']] = new
    return pairs, miss


PAIRS, MISS = table()
ORDER = sorted(PAIRS, key=len, reverse=True)


def fix(text):
    for f in V7FIX:
        text = text.replace(f['old'], f['new'])
    for o in ORDER:
        text = text.replace(o, PAIRS[o])
    return text


if __name__ == '__main__':
    print('pairs', len(PAIRS), 'missed', MISS)
    extra_hit = [f['old'][:50] for f in EXTRA if not any(f['old'] in o for o in PAIRS)]
    print('extra fixes not inside any item statement:', extra_hit)
    (W / 'split_apply13' / 'scoped_pairs.json').write_text(json.dumps({'v7': V7FIX, 'pairs': PAIRS}, ensure_ascii=False, indent=1))
