"""Variant `papercited`: the Lean prover gets only the dependencies our text cites.

  papercited.py RUN UNIT ...    writes papercited/<unit>.inputs.json and papercited/<unit>.audit.json

From the unit's original first Lean call inputs (orig_inputs.json in any earlier replay dir, else extracted again):
  - standard_tools removed;
  - dependencies: child_unit, existing_unit and definition_library entries kept (interface / notation);
    theorem_library, bookkeeping and shell entries kept only if the paper or the correspondence refers to them:
      lean_name    the full Lean name occurs in paper or correspondence;
      short_name   its last component (>= 6 characters, unique among the dependencies) occurs there   [flag];
      app_label    the paper cites it by the label our own appendix gives it, e.g. (A16)                [flag];
      statement    no name match, but >= 70% of the content words of its human statement occur in one paper
                   paragraph (or its correspondence row text)                                         [kept, flagged];
    all mathlib entries dropped;
  - everything else (paper, statement, precise_statement, correspondence, definitions, skeleton, fidelity_*) verbatim.
Deterministic; every entry gets a reason.
"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import REPO  # machine paths: py/rhpaths.py
import json
import re
import sys
from pathlib import Path

H = Path(__file__).resolve().parent
sys.path.insert(0, str(H))
import extract  # noqa: E402

ALWAYS = {'child_unit', 'existing_unit', 'definition_library'}
CHECKED = {'theorem_library', 'bookkeeping', 'shell'}
STOP = set('the a an of to in for and or is are be by with on at as that this it its from then if let we any all each every there'
           ' which such has have not no one two at most least than'.split())


def words(t):
    return [w for w in re.findall(r'[A-Za-zÀ-ÿ]{3,}', t.lower()) if w not in STOP]


def lean_tokens(text):
    return set(re.findall(r"[A-Za-z_][\w.'₀-₉]*", text))


def orig_inputs(run, uid):
    for p in sorted(H.glob(f'runs/*-{run}/units/{uid}/orig_inputs.json')):
        return json.loads(p.read_text())
    return extract.message(run, uid)[3]


LABEL = re.compile(r'^\s*(?:\*\*)?\(?((?:A|F|L)\d+[a-z]?|Fact F\d+|Lemma [A-Z]?[\w.]+|Proposition [\w.]+)\)?')


def appendix_labels(run, uid):
    """Labels the unit's own appendix (pre-Lean confirmed editor, as replayed) gives its entries: label -> Lean name."""
    s = json.loads((REPO / 'runs' / run / 'units' / uid / 'state.json').read_text())
    c = (s.get('pre_patch_verified') or {}).get('confirmed') or s['confirmed']
    out = {}
    for e in c['editor'].get('appendix') or []:
        m = LABEL.match(e.get('statement') or '')
        if m:
            out.setdefault(e['name'], m.group(1))
    return out


def build(run, uid):
    inp = orig_inputs(run, uid)
    paper, corr = inp['paper'], inp.get('correspondence') or []
    applab = appendix_labels(run, uid)
    corr_text = json.dumps(corr, ensure_ascii=False)
    toks = lean_tokens(paper) | lean_tokens(corr_text)
    paras = [p for p in re.split(r'\n\s*\n', paper) if p.strip()] + [c.get('human', '') + ' ' + c.get('lean', '') for c in corr]
    pw = [set(words(p)) for p in paras]
    deps = inp['dependencies']
    shorts = {}
    for d in deps:
        shorts.setdefault(d['name'].split('.')[-1], []).append(d['name'])
    kept, audit = [], []
    for d in deps:
        dest, name = d.get('destination'), d['name']
        rec = dict(name=name, destination=dest)
        if dest in ALWAYS:
            rec.update(keep=True, reason='always kept (' + dest + ')')
        elif dest == 'mathlib':
            rec.update(keep=False, reason='mathlib: dropped')
        elif dest in CHECKED:
            short = name.split('.')[-1]
            human = d.get('human') or ''
            if isinstance(human, dict):
                human = ' '.join(str(v) for v in human.values())
            hw = set(words(str(human)))
            best = max((len(hw & p) / len(hw) for p in pw), default=0) if len(hw) >= 4 else 0
            if name in toks:
                rec.update(keep=True, reason='lean_name in ' + ('correspondence' if name in lean_tokens(corr_text) else 'paper'))
            elif len(short) >= 6 and len(shorts[short]) == 1 and (short in toks or any(t.endswith('.' + short) for t in toks)):
                rec.update(keep=True, reason='short_name match', flag=True)
            elif name in applab and re.search(r'(?<![\w.])\(?' + re.escape(applab[name]) + r'\)?(?![\w.])', paper):
                rec.update(keep=True, reason=f'cited in the paper by its appendix label {applab[name]}', flag=True)
            elif best >= 0.7:
                rec.update(keep=True, reason=f'statement overlap {best:.2f} with a paper paragraph', flag=True)
            else:
                rec.update(keep=False, reason=f'not cited (best statement overlap {best:.2f})', human=str(human)[:200])
            rec['overlap'] = round(best, 2)
        else:
            rec.update(keep=True, reason=f'unknown destination {dest}: kept', flag=True)
        audit.append(rec)
        if rec['keep']:
            kept.append(d)
    new = {k: v for k, v in inp.items() if k != 'standard_tools'}
    new['dependencies'] = kept
    out = H / 'papercited'
    out.mkdir(exist_ok=True)
    (out / f'{uid}.inputs.json').write_text(json.dumps(new, ensure_ascii=False))
    summ = {}
    for r in audit:
        k = (r['destination'], 'kept' if r['keep'] else 'dropped')
        summ['/'.join(k)] = summ.get('/'.join(k), 0) + 1
    (out / f'{uid}.audit.json').write_text(json.dumps(dict(unit=uid, run=run, counts=summ, entries=audit), ensure_ascii=False, indent=1))
    return summ


if __name__ == '__main__':
    args = sys.argv[1:]
    for run, uid in zip(args[::2], args[1::2]):
        print(uid, build(run, uid))
