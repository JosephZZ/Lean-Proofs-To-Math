"""Library/Mathlib entries of the original standard_tools list that a reconstruction uses although they appear
nowhere in the other inputs (paper, correspondence, dependencies, definitions, skeleton, fidelity skeleton):
for notools runs these were found by the prover itself (search / own knowledge)."""
import json, re, glob
from pathlib import Path
import analyze as A
REPO = A.REPO
out = {}
for rf in sorted(glob.glob('runs/*/units/*/result.json')):
    r = json.load(open(rf)); ud = Path(rf).parent
    inputs = json.load(open(ud / 'orig_inputs.json'))
    other = json.dumps({k: v for k, v in inputs.items() if k != 'standard_tools'}, ensure_ascii=False)
    otoks = set(re.findall(r"[A-Za-z_][\w.'₀-₉]*", other))
    tools = json.load(open(REPO / 'runs' / r['run'] / 'units' / r['unit'] / 'standard-tools.json'))['tools']
    fresh = [t for t in tools if not A.used(t['name'], otoks)]
    rec = ud / f"reconstructed-{r['lean_rounds']}.lean"
    orig = REPO / 'runs' / r['run'] / 'units' / r['unit'] / 'reconstructed-1.lean'
    def cnt(p, kinds):
        toks = A.tokens_of(p)
        return sum(A.used(t['name'], toks) for t in fresh if (t.get('origin') == 'mathlib') == (kinds == 'mathlib'))
    out[(r['variant'], r['unit'])] = dict(
        hidden_lib=sum(t.get('origin') != 'mathlib' for t in fresh), hidden_mathlib=sum(t.get('origin') == 'mathlib' for t in fresh),
        lib=cnt(rec, 'lib'), mathlib=cnt(rec, 'mathlib'), orig_lib=cnt(orig, 'lib'), orig_mathlib=cnt(orig, 'mathlib'))
for k, v in out.items():
    print(k, v)
tot = {}
for (var, u), v in out.items():
    t = tot.setdefault(var, dict.fromkeys(v, 0))
    for kk in v: t[kk] += v[kk]
print(tot)
json.dump({f'{a}|{b}': v for (a, b), v in out.items()}, open('found.json', 'w'), indent=1)
