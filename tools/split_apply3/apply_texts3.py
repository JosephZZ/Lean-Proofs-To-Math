"""split_apply3: one text change in the plan core idea of each of the 5 units that were partial in the receiver check
(artifacts/SUMMARY.md after split_apply2). Idempotent: an edit whose new text is already present is skipped."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json, sys
sys.path.insert(0, f'{WORK}/split_apply3')
from apply_lib import edit_unit, insert_after

S = json.load(open(f'{WORK}/split_apply3/sentences.json'))


def ins(field, anchor, new):
    def f(d):
        if new.strip() in d[field]:
            return
        d[field] = insert_after(d[field], anchor, new, field)
    return f


def prepend(field, new):
    def f(d):
        if new.strip() not in d[field]:
            d[field] = new + d[field]
    return f


edit_unit('TR3', 'U0.4.1.1.1.5.2', plan_fn=ins('core_idea', S['A_anchor'], S['A']),
          note='receiver failure (frame-value index with g vs 1): core idea names the bridge and the library entries that carry it')
edit_unit('TR2', 'U0.5.1.2.3.1.1', plan_fn=ins('core_idea', S['B_anchor'], S['B']),
          note='receiver failure (tame generator for the modulus at the new prime): core idea names the fresh tame generator and the library entries')
edit_unit('TR2', 'U0.5.1.3.2.2.2.2.3', plan_fn=prepend('core_idea', S['C']),
          note='G1 (c, missing detail): part (i) is Theorem B (rank-free cup bound at large weights) at exponent 0, stated in the core idea')
edit_unit('TR3', 'U0.5.1.3.2.2.2.2.3.1.1', plan_fn=ins('core_idea', S['D_anchor'], S['D']),
          note='receiver failure (lift of the length problem to the deep elements): core idea names relLength_comap and the target N_{c+} + K_c')
edit_unit('TR3', 'U0.5.2.1.1.1.1.1.1', plan_fn=ins('core_idea', S['E_anchor'], S['E']),
          note='receiver failure (small-side non-standard vanishing): core idea says the support condition is automatic on the small side (gram_map_real)')
print('done')


# --- round 2 (after the first rerun, summarytest/s5/raw/round1/)
def rep(field, old, new):
    def f(d):
        if new in d[field]:
            return
        assert d[field].count(old) == 1, (field, old[:60], d[field].count(old))
        d[field] = d[field].replace(old, new, 1)
    return f


def chain(*fs):
    def f(d):
        for g in fs:
            g(d)
    return f


edit_unit('TR2', 'U0.5.1.3.2.2.2.2.3', plan_fn=chain(rep('core_idea', S['C2_old'], S['C2_new']), rep('core_idea', S['C3_old'], S['C3_new'])),
          note='round 2, receiver failure (Theorem B in the core idea not used): say it is cited as a known theorem, check its hypotheses, and that it covers every sign')
edit_unit('TR3', 'U0.5.2.1.1.1.1.1.1', plan_fn=chain(rep('core_idea', S['E2_old'], S['E2_new']), rep('proof_outline', S['O1_old'], S['O1_new']),
                                                     rep('proof_outline', S['O2_old'], S['O2_new']), rep('proof_outline', S['O3_old'], S['O3_new'])),
          note='round 2, G1 (a, the cutoff, already named in paper §4.1/4.6-4.7) and G2 (c, character cancellation): clauses in the core idea; outline corrected to the paper (cutoff with l1, m1; nu_E(u) = nu(u)^2)')
print('round 2 done')
