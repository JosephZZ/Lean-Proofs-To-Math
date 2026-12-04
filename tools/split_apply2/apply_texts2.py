"""split_apply2: named results for the two thin new concepts and one sentence per missing-detail gap (receiver check,
artifacts/SUMMARY.md). Idempotent: an edit whose new text is already present is skipped."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json, sys
sys.path.insert(0, f'{WORK}/split_apply2')
from apply_lib import edit_unit, insert_after

S = json.load(open(f'{WORK}/split_apply2/sentences.json'))


def ins(field, anchor, new):
    def f(d):
        if new.strip() in d[field]:
            return
        d[field] = insert_after(d[field], anchor, new, field)
    return f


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


# --- 1. thin new concepts as named results
U = 'U0.3.3.3.1.3.1.1'
edit_unit('TR2', U, plan_fn=chain(ins('core_idea', 'and reading one coefficient', S['N1_core']),
                                  ins('core_idea', 'at each of the q points ι_i(r).', S['T1'])),
          note='item 1 G4 (a, named result) core idea: perturbed collapse (Lemma 5.3), carrying G1+G2 (c); item 2 G3 (c) weightings sentence')
edit_unit('TR2', U, editor_fn=chain(rep('paper', '**Lemma 5.3.**', S['N1_paper_name']),
                                    ins('paper', 'viewed as a polynomial in T.', S['N1_paper_sentence'])),
          note='item 1 G4: paper §5 Lemma 5.3 named (perturbed collapse) + one sentence before it')

U = 'U0.5.3.1.7.1'
edit_unit('TR3', U, plan_fn=rep('core_idea', S['N2_core_old'], S['N2_core']),
          note='item 1 G1 (a, named result) core idea: translation identity for the vector kernel (Lemma 3)')
edit_unit('TR3', U, editor_fn=rep('paper', '**Lemma 3.**', S['N2_paper_name']),
          note='item 1 G1: paper §3 Lemma 3 named (translation identity for the vector kernel)')

# --- 2. missing details
U = 'U0.4.1.1.1'
S3_outline = ' In particular, since each lift n_j reduces to s_j ∈ Ω_Σ, the sieve-system result (Theorem B(i)) gives (n_j)_T ∈ Z for the same intermediate group K(g) ⊆ Z ⊆ K that is used in its sieve system (Theorem B(ii)); this is the fixing hypothesis of the block bound, and it is how the vector-fixing condition on s reaches the frequency sieve.'


def move_s3(p):
    if S3_outline in p['proof_outline']:
        assert p['proof_outline'].count(S3_outline) == 1
        p['proof_outline'] = p['proof_outline'].replace(S3_outline, '', 1)
    ins('core_idea', 'then bounds the frequencies.', S['S3_core'])(p)


edit_unit('TR2', U, plan_fn=move_s3, note='item 2 G1 (c): earlier sentence S3 moved from outline Step 6 into the core idea')


def blocks_child(p):
    c = next(x for x in p['children'] if x['name'] == 'Filling.IsFillingLevel.sum_blocks_le_topKernel')
    if S['T2'] not in c['precise_statement']:
        c['precise_statement'] = c['precise_statement'].rstrip() + ' ' + S['T2']


edit_unit('TR2', U, plan_fn=blocks_child, note='item 2 G2 (c): block-bound child precise statement (truncated finite p-sums, distinct data)')

U = 'U0.4.1.1.1.5.4'
edit_unit('TR3', U, plan_fn=chain(rep('core_idea', S['T3_old'], S['T3']),
                                  ins('core_idea', 'max(‖𝗀‖_∞, N^fΔ_j)/Δ_j', S['T4'])),
          note='item 2 G1 (c) test vectors and G2 (c) r ≤ 1 + (j−ϱ)₊, as clauses in the two-sentence core idea')

U = 'U0.5.1.3.2.1'
edit_unit('TR2', U, plan_fn=chain(ins('core_idea', 'into its Fitting ideal.', S['T5']),
                                  ins('core_idea', 'the product of the block determinants and constant terms', S['T6'])),
          note='item 2 G1 (c) rows ν_i and G2 (c) determinant of M(l), core idea')

U = 'U0.5.1.3.2.2.2.2.3'


def walk(p):
    for k in ('T7', 'T8'):
        if S[k].strip() not in p['core_idea']:
            p['core_idea'] = p['core_idea'].rstrip() + S[k]


edit_unit('TR2', U, plan_fn=walk, note='item 2 G1 (c) walk data and G2 (c) standard exponents / fill values, core idea (appended)')

U = 'U0.5.4.1.1.1.1'
edit_unit('TR3', U, plan_fn=ins('core_idea', 'up to an error of size sup|y|/m', S['T9']),
          note='item 2 G1 (c) translates α = (z ⊕ 1)ω, core idea')
print('done')
