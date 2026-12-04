"""Spot check: does the English definition (Full Proof Appendix D, or inline notation) say the same as the Lean definition?"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[3] / 'py'))
from rhpaths import LEAN_PROJECT, WORK  # machine paths: py/rhpaths.py
import json, re, random, sys, subprocess
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, f'{WORK}/journal_pilot')
from pilot import codex
HERE = Path(__file__).resolve().parent
SRC = Path(f'{LEAN_PROJECT}/src')
LP = Path(f'{WORK}/longpaper/long_paper.md').read_text()
FILES = {p: p.read_text() for p in SRC.rglob('*.lean')}
DECL = re.compile(r"(?m)^(?:@\[[^\]]*\]\s*)?(?:private |protected |noncomputable |nonrec )*(?:def|structure|abbrev|class|inductive|instance)\s+(\S+)")

def lean_src(name, maxlines=60):
    last = name.split('.')[-1]
    hits = []
    for p, t in FILES.items():
        for m in DECL.finditer(t):
            d = m.group(1)
            if d == name or d == last or d.endswith('.' + last):
                start = t.rfind('\n\n', 0, m.start()) + 2
                nxt = DECL.search(t, m.end())
                end = nxt.start() if nxt else len(t)
                body = '\n'.join(t[start:end].splitlines()[:maxlines])
                hits.append((0 if d == name or d.endswith(name) else 1, f'-- {p.relative_to(SRC)}\n{body}'))
    hits.sort(key=lambda h: h[0])
    return '\n\n'.join(h[1] for h in hits[:2])

PROMPT = '''You compare a mathematical definition written in English (from a human-readable translation of a Lean proof) with the Lean definition it is supposed to translate.
Question: would a mathematician who reads ONLY the English get the same object as the Lean definition? Report every difference in content:
missing or extra hypotheses/conditions, different formula, different domain/indexing, normalisation or sign/convention differences (e.g. a stored 2λ), implicit structure the Lean object carries that the English never mentions.
Ignore pure notation and presentation. If you cannot see a referenced Lean definition, say what you assumed.
Verdict: MATCH (same object), ENGLISH_WIDER (English allows more objects / omits a condition), ENGLISH_NARROWER, DIFFERENT (different object or formula), UNCLEAR.
Return only JSON: {"verdict": "...", "differences": ["..."], "explanation": "2-4 sentences"}
'''

def items(k, seed):
    D = re.findall(r'<a id="(d-[^"]+)"></a>\*\*(Definition [^*]+)\*\*(.*?)\*Lean: `([^`]+)`\.\*', LP)
    random.Random(seed).shuffle(D)
    out = [dict(id=a, label=l, english=e.strip(), lean=n) for a, l, e, n in D[:k]]
    out.append(dict(id='ctrl-Space', label='hermitian space (control, used throughout, e.g. Theorem 2.1.2)', lean='Space',
                    english='A hermitian space V over the CM field E with signs ε (no further structure stated in Theorem 2.1.2: "Let V, V′, V″ be hermitian spaces over E with gradings 𝒴, 𝒴′, 𝒴″").'))
    out.append(dict(id='ctrl-letterRep', label='ρ (control, Theorem U0.3.3.3.1 data)', lean='TwistingData.letterRep',
                    english='ρ(g) = ⊗_s Sym^n(ι_s(g)) is the Φ×Φ matrix of g ∈ GL_k(W) acting on forms (Φ = maps ℤ/N → monomials of degree n in k variables; ι_s the embeddings/letters of the twisting data).'))
    return out

def run(it):
    src = lean_src(it['lean'])
    it['lean_source'] = src
    if not src:
        return it | {'verdict': 'NO_SOURCE'}
    r = codex(HERE / 'out' / f"{it['id']}.json",
              PROMPT + f"\n# ENGLISH ({it['label']})\n{it['english']}\n\n# LEAN `{it['lean']}`\n```lean\n{src}\n```\n",
              lambda o: o.get('verdict') in ('MATCH', 'ENGLISH_WIDER', 'ENGLISH_NARROWER', 'DIFFERENT', 'UNCLEAR'))
    return it | r

if __name__ == '__main__':
    its = items(10, 20261201)
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(run, its))
    (HERE / 'results.json').write_text(json.dumps(res, ensure_ascii=False, indent=1))
    for r in res:
        print(r['id'], r['lean'], r['verdict'], '|', r.get('explanation', '')[:300])
