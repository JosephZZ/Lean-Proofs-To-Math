"""v15 = v14 + two statement fixes found from persistent failures (extra2.json) + manual start state for U0.3.1
(promotion of Data.exists_last_stage_map). Units: the three v14 failures."""
from pathlib import Path
H = Path(__file__).resolve().parent
s = (H.parent / 'split_apply14' / 'loop.py').read_text()
def rep(old, new):
    global s
    assert s.count(old) == 1, old[:70]
    s = s.replace(old, new)
rep("fix = _SC.fix  # statement-scoped fixes", '''_EX2 = json.loads((OUT / 'extra2.json').read_text())['fixes']


def fix(text):
    text = _SC.fix(text)
    for f in _EX2:
        text = text.replace(f['old'], f['new'])
    return text''')
rep("V7 = json.loads((WORK / 'split_apply13' / 'final.json').read_text())", "V7 = json.loads((WORK / 'split_apply14' / 'final.json').read_text())")
rep("'from': 'split_apply13 final'", "'from': 'split_apply14 final'")
(H / 'loop.py').write_text(s)
print('ok')
