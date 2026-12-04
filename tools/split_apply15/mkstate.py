import json
from pathlib import Path
H = Path(__file__).resolve().parent
v14 = json.loads((H.parent / 'split_apply14/final.json').read_text())
r1 = json.loads((H.parent / 'split_apply14/r1/state/U0.3.1.json').read_text())
core = ("For a ramified source form, test the lift against arbitrary forms on Y_m and unfold the theta integrals successively, "
        "using [Data.unfoldStage_even] to identify the terminal function on the embedded definite group as a matrix coefficient of the paired chain "
        "and Schur orthogonality to express its Bessel period as a scalar times the restriction pairing of [Data.exists_last_stage_map] (ii). "
        "[Data.exists_isAdmissibleComb_unfolding] at the last grading (stage m−1) then gives the tested lift as one twist-independent scalar times this pairing "
        "evaluated on an admissible tensor, with column invariance from finite-evaluation equivariance, while [Data.exists_isAdmissibleComb_reducedVacuum] "
        "supplies the reduced-vacuum expansion for a single nonzero source rescaling that clears the denominator. "
        "[Data.exists_isGoodDatum_of_invariant] converts the normalized tensor into a good chain datum by expanding into level-qN translates and recovering "
        "the chain-at-N identity by projection, and [Data.exists_last_stage_map] (i) turns the resulting equality of restricted pairings into equality of the lifts.")
promos = v14['U0.3.1']['promotions'] + [{'lean_name': 'Data.exists_last_stage_map', 'name': 'Last-stage restriction',
          'why': 'It carries the final theta lift from X_m to Y_m: the period formula against the restriction and the identification of the lift.'}]
st = {'core_idea': core, 'promotions': promos, 'from': 'manual: promote Data.exists_last_stage_map', 'compressed': True}
p = H / 'r1/state/U0.3.1.json'; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(st, ensure_ascii=False, indent=1))
print(len(core.split()), promos)
