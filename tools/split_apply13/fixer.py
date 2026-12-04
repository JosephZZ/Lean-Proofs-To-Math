"""Runtime statement-scoped fixer: loads scoped_pairs.json (written by scoped.py) + split_apply7 fixes."""
import json
from pathlib import Path
H = Path(__file__).resolve().parent
_d = json.loads((H / 'scoped_pairs.json').read_text())
V7FIX, PAIRS = _d['v7'], _d['pairs']
ORDER = sorted(PAIRS, key=len, reverse=True)
def fix(text):
    for f in V7FIX:
        text = text.replace(f['old'], f['new'])
    for o in ORDER:
        text = text.replace(o, PAIRS[o])
    return text
