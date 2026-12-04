# Receiver-check fixes applied (split_apply3, 2026-11-29)

Goal: every one of the 113 live units sufficient in the summary-only receiver check (stage ③). Before this round: 108 sufficient, 5 partial (`artifacts/SUMMARY.md` after split_apply2). Of the five, four were judged to have only a receiver failure (the step was in the material but not used) and one, U0.5.1.3.2.2.2.2.3, had one missing-detail gap (class c). A receiver failure was treated as a defect to fix as well: for each, the cause was located in the material (a needed fact sitting in a library entry or a child statement with nothing in the core idea pointing to it, or a notation that hid the step) and made explicit with a minimal text change. No new concept, unit, plan row, library entry, paper text or Lean file was added or changed.

**Backups** (taken before any edit) are in `split_apply3/backup/`: consistent copies of `runs/TR2/store.sqlite` and `runs/TR3/store.sqlite` (sqlite backup API); `state.json`, `paper.md` and `appendix.json` of the five units in every run that holds them; the reader cards, manifest, `core_zh.json` and reader app files; the long paper and its labels; the whole `site-v1/` and `site-v1.tar.gz`; `artifacts/SUMMARY.md`, `summary_data.json` and the five units' artifact folders.

**Reverting:** copy the files back. `split_apply3/edits.jsonl` logs every write (unit, run, plan fields changed, whether the paper changed, stores written). State and store writes held `runs/<RUN>/dispatch.lock` (fcntl).

**Scripts:** `backup.py`, `apply_lib.py` (copy of the split_apply2 helper, logging here), `apply_texts3.py` (both rounds, idempotent), `sentences.json`, `diffs.py` (full before/after in `work/diffs.txt`). Receiver rerun: `summarytest/s5/`.

**Placement.** All changes are in the plan core idea (`confirmed.plan.core_idea`, and `closing.confirmed.plan.core_idea` where present, in the passed run's `state.json`, and `core_idea` of the unit's store record in TR2 and TR3 wherever it has one), the summary the agents and the receiver use. In U0.5.2.1.1.1.1.1.1 the plan proof outline was also corrected in three places where it disagreed with the paper. Editor texts and papers are unchanged.

## 1. Diagnoses and changes

### U0.4.1.1.1.5.2 (TR3): receiver failure

- **Why the receiver missed it.** The pair weight carries the frame-value index o(γ; T°) taken with the idele 1, while the lattice-point count (Theorem A) needs it taken with g. The precise statement writes o(γ; T°) without the idele, so the receiver read the divisibility hypothesis as trivial. The three facts that bridge the two (tower law, finite row index i_j ≥ 1, g-scaling of nested lattices) were library entries, but nothing connected them to the factor [Ô^r : gÔ^r] in the weight.
- **Change:** core idea, after "…therefore costs only a power of b that is small against τ." inserted:
  > Here the lattice-point count (Theorem A, [Filling.tsum_invPowWeight_le_of_codim_le]) needs the frame-value index taken with the idele g, while the pair weight carries it taken with the idele 1; the factor [Ô^r : gÔ^r], r = min(j, ϱ), is what bridges the two: by the tower law o(γ; T°) with g divides o(γ; T°) with 1 times [M′ : gM′], M′ the span of the first ϱ conjugated frame rows, and since a term of level j has finite row index i_j ≥ 1 ([Filling.one_le_xRowsIndex_and_saturationIndex]), scaling by g gives [M′ : gM′] = [N_j : gN_j] for the span N_j of the first r rows ([Filling.submoduleIndex_gIdele_smul]), which divides [Ô^r : gÔ^r].

### U0.5.1.2.3.1.1 (TR2): receiver failure

- **Why the receiver missed it.** The core idea says "together with the reciprocity relation at that prime and its conjugate" but not that reciprocity needs tame generators for the modulus, which the chosen γ_P need not be. The receiver therefore assumed γ_P was one and suspected a missing hypothesis, although the tame-generator entries were in the library.
- **Change:** core idea, after "…together with the reciprocity relation at that prime and its conjugate." inserted:
  > Reciprocity needs tame generators for the modulus ℓ^{M+1} that kills the module, which the chosen γ_P need not be: take a fresh tame generator δ at A ([exists_isTameGeneratorFor]); δ^{−c} is one at Ā because c inverts roots of unity; and the tame-inertia lemma ([IsTameGeneratorFor.exists_apply_eq_nsmul]) applied to the paired map g ↦ (x′(g), x′(g^{−c})), which is additive on I_A, gives a single k with x′(γ_P) = k·x′(δ) and x′(γ_P^{−c}) = k·x′(δ^{−c}), so reciprocity is applied at δ and δ^{−c} to multiples of k·x′.

### U0.5.1.3.2.2.2.2.3 (TR2): gap G1 (c), then receiver failure

- **Gap.** Part (i) is Theorem B (rank-free cup bound at large weights, proved earlier) at exponent 0, which was not in the receiver's material. Decider's fix: state Theorem B and say that part (i) is its application at exponent 0. As in split_apply2, a fix naming a library entry or the outline went into the core idea.
- **Round 1:** prepended to the core idea:
  > Part (i) is the rank-free cup bound at large weights (Theorem B: if P pairs sides T and S with third side R, ℓ^κE^a kills the cokernels of R, T and S at every letter, ℓ divides no nonzero integer within 6(a+η+W) of 0 or ±b_i, U^T_i lies in the window (η, −ε_i, b_i, W) and U^S_i in (η, ε_i, b_i, W), and either no letter jump of T or S lies in [−a, 0) or the chart is unramified with ℓ ≥ 5, η ≥ 1 and every U^S_i ⊆ [−η, 0], then the scaled cup bound with exponent H holds for all classes whenever H ≥ 3(κ + (48(a+η+W)+4)·d), d the different exponent) applied with κ = 0 at exponent H = 0, which is possible because the chart is unramified (d = 0); the hypothesis of (i) is its last alternative, since the letter jump sets add only 0, and 0 ∉ [−a, 0) while 0 ∈ [−η, 0]. Part (ii) runs the walk with every letter a cut.
- **Round 1 result:** partial, now as a receiver failure: the judge found Theorem B stated in the core idea, but the receiver still built the points of L itself and got stuck at letters with ε_i = −1. The cause is that the statement read as a description, and the next sentence of the core idea (the walk) invited a construction.
- **Round 2:** in the same sentence, "Part (i) is the rank-free cup bound at large weights (Theorem B: " became
  > Part (i) needs no construction of points of L: it is a direct citation of the rank-free cup bound at large weights, a result proved earlier that is used here as a known theorem (Theorem B:
  and "…and 0 ∉ [−a, 0) while 0 ∈ [−η, 0]. Part (ii) runs the walk with every letter a cut." became
  > and 0 ∉ [−a, 0) while 0 ∈ [−η, 0], its condition on cokernels holds with κ = 0 by the cokernel killers at (s, t) = (0, a), and its gap and window conditions are hypothesis (3) and the windows of the statement; this covers both alternatives of (i) and every sign ε_i at once. The rest of this summary concerns part (ii), which runs the walk with every letter a cut.

### U0.5.1.3.2.2.2.2.3.1.1 (TR3): receiver failure

- **Why the receiver missed it.** The core idea speaks of the deep constants and of "modulo the kernel lattice" but not that the relation criterion has to be applied on the lattice of deep elements with target N_{c⁺} + K_c; [relLength_comap] was in the library with nothing pointing to it. Working with the deep constants, the receiver could not show that the defects are kernel elements.
- **Change:** core idea, after "…a deepening operator multiplies by ℓ^{cost} modulo the kernel lattice" inserted:
  > (each step is run on the lattice of deep elements, not on the deep constants: as D(o) is the projection π(N_o) of the deep elements N_o with exponents −u, [relLength_comap] and antitonicity reduce the step to the length of N_c modulo N_{c⁺} + K_c, K_c the kernel-lattice part with exponents c, and with this target a relation ℓx_j ∈ N_{c⁺} + K_c in [Lift.relLength_le_of_relations] already writes ℓx_j = x′_j + κ_j with κ_j ∈ K_c, which strictness ([Lift.KummerChart.PairingSide.exists_inclKer_eq_of_projTriv_eq_zero]) lifts to Y, so the counting lemma applies to these lifts)

### U0.5.2.1.1.1.1.1.1 (TR3): receiver failure, then G1 (a) and G2 (c)

- **Why the receiver missed it.** "At all other indices both coefficients vanish: by the support condition" did not say that on the small side the support condition holds automatically; the needed entry [gram_map_real] was in the library, but the receiver replaced the step by an unsupported argument.
- **Round 1:** core idea, after "At all other indices both coefficients vanish: by the support condition," inserted:
  > which on the small side is automatic, because every Gram matrix x*·diag(t′)·x is represented by t′ ([gram_map_real]), so the non-standard clause of [thetaTerm_stdDatum_spec] for the pair (X, V′) applies with T = t′,
- **Round 1 result:** partial; the small-side point was now recovered, but a fresh receiver missed two points that the earlier receiver had recovered from library entries alone, and the judge classed them as summary gaps: G1 (decided class a, thin, `named_result`), the finite-place cutoff of the integration in stages; G2 (decided c), the piece-by-piece cancellation of the Levi character in the constant. The cutoff is already a named object of the paper ("Where the depth lies: the cutoff", §4.1, §4.6, §4.7), so naming it needed no paper change; it is now named in the core idea. The decider for G2 put its fix in the outline, which the receiver does not see, so its content went into the core idea, as in split_apply2.
- **Round 2:** in the core idea, "At standard indices, integrating in stages from [U(V′ ⊕ W₁)] to [U(W₁)] turns the large-side coefficient into exactly the slice-wise period of the hypothesis, so the two coefficients agree with a constant proportional to l(𝔠)." became
  > At standard indices, integrating in stages from [U(V′ ⊕ W₁)] to [U(W₁)], with the cutoff ϑ(g) = ρ(g_∞)·𝟙(diag(l₁, m₁)·g_f ∈ K_f for some l₁ ∈ U_b(𝔸_f), m₁ ∈ U_n(𝔸_f)) (where ϑ vanishes, Witt's theorem over Ô kills the large-side term; where it does not, the finite part is moved into K_f, which fixes the standard row datum, so the p of hypothesis (4) is used only through its infinite component), turns the large-side coefficient into exactly the slice-wise period of the hypothesis, so the two coefficients agree with the constant c = R·κ·ε·ν_E(a)·l(𝔠) (R the constant of integration in stages, a = det(α·x_{V′}), κ the ratio of the vacuum factors times |a|^{n/2}, ε the frame unit). Indeed, writing the index as q = α·x_{V′}·Y and B = y⁻¹Y, with finite part x = y_f⁻¹Y_f ∈ GL_b(Ô) and infinite determinant z = (det B_w)_w, the Levi character ν_E(det q) = ν_E(a)·ν_E(det y)·ν_E(z)·ν_E(det x) cancels piece by piece: ν_E(a) goes into c, ν_E(det y) = ν(det y)² is the mismatch between the twists νυ^{n/2} and ν⁻¹υ^{n/2} of the two theta functionals, ν_E(z) cancels against hypothesis (4), and ν_E(det x) cancels χ⁻¹(det x)/χ⁻¹(det x̄), while |det y| = |det x| = 1.
- **Outline corrections** (decider fixes, to agree with the paper; the receiver does not see the outline):
  - Step 0: "if some l makes the block sum diag(1,l)·g_f lie in the standard maximal compact subgroup K_f" → "if some l₁ ∈ U_b(𝔸_f) and m₁ ∈ U_n(𝔸_f) make diag(l₁, m₁)·g_f lie in the standard maximal compact subgroup K_f";
  - Step 5: "(no l puts diag(1,l)·g_f into K_f)" → "(no l₁, m₁ put diag(l₁, m₁)·g_f into K_f)";
  - Step 5: "ν_E evaluated on norm-one determinants is ν;" → "for a norm-one determinant u, ν_E(u) = ν(u/ū) = ν(u)²;".

## 2. Receiver check rerun

Same procedure, models and prompts as `artifacts/` (receiver Sonnet 5.5 medium; judge Opus 5.5 high; for summary gaps two judges, Opus and Sonnet, and one Opus decider; material as in `build_full.py`). Scripts and raw outputs: `summarytest/s5/` (round 1 of the two units that needed a second round in `raw/round1/`). U0.4.1.1.1.5.2 and U0.5.1.2.3.1.1 were last judged in the full-material rerun, whose judge prompt did not ask for an adequacy note; they now have the current prompt. Artifacts regenerated in `artifacts/<UNIT>/`, the whole earlier folder (with any older `prev/`) moved to `artifacts/<UNIT>/prev/`; `summary_data.json` and `SUMMARY.md` updated.

| unit | before | round 1 | round 2 |
|---|---|---|---|
| U0.4.1.1.1.5.2 | partial (receiver failure) | sufficient | — |
| U0.5.1.2.3.1.1 | partial (receiver failure) | sufficient | — |
| U0.5.1.3.2.2.2.2.3 | partial (G1 c) | partial (receiver failure) | sufficient |
| U0.5.1.3.2.2.2.2.3.1.1 | partial (receiver failure) | sufficient | — |
| U0.5.2.1.1.1.1.1.1 | partial (receiver failure) | partial (G1 a, G2 c) | sufficient |

Over the 113 live units: **113 sufficient**, 0 partial, 0 insufficient (before: 108 / 5 / 0).

## 3. Regenerated outputs

- **Reader cards:** none rebuilt. A card's inputs are the unit's paper, its editor statement and core idea, and its parent's and children's editor texts (`build_cards.py`, rules v2); none of these changed.
- **"Summary used by the agents" box:** shows the new plan core ideas; Chinese translations of the 5 new texts added to `reader/app/core_zh.json` by `core_zh.py` (translate, then one check pass). Log: `split_apply3/core_zh.log`.
- **Long paper** (`assemble_final.py`): rerun; `long_paper.md` is byte-identical (it is built from papers and editor texts); 113 final units, unresolved references 8 (unchanged).
- **Named results:** unchanged (no paper or result name changed), so `named/build_named.py` was not rerun.
- **Reader page** (`build_reader.py`) and **site** (`build_site.py`, current version; KaTeX from `site-v1-vendor`); program link check: 0 broken, no missing KaTeX fonts. `site-v1.tar.gz` repacked.
