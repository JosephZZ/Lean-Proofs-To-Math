# Reorganisation of the compact Lean proof by meaning units — report

Tool: `v2c/tools/reorg/` (`python3 reorg.py all`). Output: `$RH_HOME/units-compact/` (a Lake project). Build copy: `$RH_HOME/units-compact-build/`.
Inputs (read only): `grh-lean/grh-compact` (sources and the `.ilean` declaration ranges of its build), `v2c/data/map-compact` (dependency graph), `v2c/runs/c1/store.sqlite` (units, coverage rows, library names; opened read-only). The decomposition was taken as it stood at generation time; U0.3.3.2.1.1 (still being decomposed) was treated as final. Rerun the tool to pick up later changes.

Contents of the output: `RHUnits/U0_riemannHypothesis/…` (one folder per unit of the store: `paper.md` placeholder naming the unit and its statement, `ThisUnitProof.lean` with the unit's own declarations, `DirectSubunits/`, `IndirectSubunits/`), `Definitions/`, `Library/`, `Bookkeeping/`, `unused/` (verbatim code, by original file), `Libraries/theorems.md` and `Libraries/definitions.md` (names, location, citing units), `index.tsv` (every declaration name → destination, folder, file, line, original file, original line), `lakefile.toml`, `lake-manifest.json`, `lean-toolchain` (same Mathlib and toolchain as the original).

## 1. MOVE checker

Result: **PASS** (`python3 reorg.py check`; it runs before any build, and `build` refuses to run unless it passed).

What it verifies, from the two trees only (no compiling, no placement data):

1. Both trees are split into top-level pieces. *Blocks* are declarations (with doc comment, attributes and `open … in`/`omit … in` prefixes), global commands (`attribute [simp] x`, `scoped[NS] attribute`, `export`, `deriving instance`, `grind_pattern`) and comment runs.
2. The multisets of SHA-256 hashes of the blocks are equal: every original block appears in the new tree exactly as often as in the original, byte for byte, and nothing else appears.
3. Every other piece of the new tree is generated material of an allowed kind: an `import` line, `section`, `end`/`end X`, or a byte-for-byte copy of an original scope command (namespace/section openers, `open`, `variable`, `include`, `omit`, `universe`, `set_option`, `seal`/`unseal`, `attribute [local …]`/`attribute [-…]`, `local grind_pattern`).
4. Every non-blank line of the new tree lies in a block or in an allowed piece.
5. Independent of the splitter: for every declaration range recorded by Lean in the original build (`.ilean`), the text of those lines occurs as often in the new tree as in the original.

| quantity | value |
|---|---|
| original files | 794 |
| original blocks | 11936 |
| distinct original block texts | 11934 |
| new files | 3561 |
| new blocks | 11936 |
| missing blocks | 0 |
| extra blocks | 0 |
| blocks appearing more often than in the original | 0 |
| disallowed generated pieces | 0 |
| uncovered lines | 0 |
| stray .lean files | 0 |
| declaration ranges checked (.ilean) | 10961 |
| declaration ranges with a different count | 0 |
| original blocks by kind | comment: 805, decl: 10976, global: 155 |

Generated lines/pieces in the new tree:

| kind | count |
|---|---|
| copy of original: attribute [local/-] | 2811 |
| copy of original: include | 523 |
| copy of original: local | 8 |
| copy of original: namespace | 993 |
| copy of original: noncomputable section | 1293 |
| copy of original: omit | 195 |
| copy of original: open | 3904 |
| copy of original: seal | 571 |
| copy of original: set_option | 48 |
| copy of original: universe | 2 |
| copy of original: unseal | 6 |
| copy of original: variable | 6728 |
| end | 6509 |
| import | 1529690 |
| section | 4223 |

The scope commands beyond `namespace`/`section`/`open`/`variable`/`end` (`include`, `omit`, `seal`, `set_option`, `universe`, local attributes) are not new text: each is a verbatim copy of the original command in effect at the declaration's original position, which Lean needs to elaborate the declaration as before. The pieces of one original file inside a new file are wrapped in one generated `section … end`, and inside it the original namespaces/sections are opened, extended and closed exactly as in the original file, so these copies act exactly where they acted before (including local instances and local attributes declared by the pieces). The many `import` lines come from each file importing its whole transitive closure in original order (see section 4).

Mutation test of the checker (`python3 tests/test_check.py`): changing one byte of a declaration, deleting a block, duplicating a block, adding a `set_option` line, adding an `open` line and adding a comment are each detected; the unmodified copy passes.

## 2. Where the declarations went

Original project: {'import': 1400, 'comment': 805, 'decl': 10976, 'global': 155, 'context': 4971} pieces (10960 Lean declaration names with source ranges; 12721 map declarations located in the project). Reachable from `riemannHypothesis`: 11123 pieces (10790 through proof terms alone; the rest through uses that leave no trace in proof terms but are needed to elaborate: identifiers in `simp [..]` and `variable` binders, instances, rfl-simp lemmas, attributes — see the dependency rules below). unused/ holds what is unreachable even with these uses counted.

Pieces per destination (decl = declaration pieces, global = global commands, comment = comment runs):

| destination | decl | global | comment | Lean names |
|---|---|---|---|---|
| RHUnits | 156 | 0 | 27 | 156 |
| Definitions | 6425 | 134 | 458 | 8108 |
| Library | 3970 | 15 | 300 | 3989 |
| Bookkeeping | 418 | 6 | 20 | 463 |
| unused | 7 | 0 | 0 | 7 |

"Lean names" counts every name a piece declares (structure fields, generated instances, equation lemmas indexed by the map, …); `index.tsv` has 12723 rows.

Files: {'RHUnits': 122, 'Definitions': 1608, 'Library': 1515, 'Bookkeeping': 313, 'unused': 3}. A destination (folder + original file) is split into parts (`<file>_2.lean`, …): each part is a contiguous run of its original file (a piece of another destination in between ends the run), a part that is imported takes no later pieces, a local-attribute group gets a part of its own, and parts are split further if imports would form a cycle. Number of (destination, original file) pairs by number of parts: {'1': 631, '2': 335, '3': 200, '4': 103, '5': 73, '6': 37, '7': 26, '8': 11, '9': 9, '10': 1, '11': 6, '12': 1, '13': 3, '14': 1, '15': 1, '16': 2}.

Units: 122 folders. Declaration pieces per unit file:

| unit | pieces | folder |
|---|---|---|
| U0 | 5 | `RHUnits/U0_riemannHypothesis` |
| U0.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.1_entireL_ne_zero_of_primeError_le` |
| U0.2 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.2_exists_data` |
| U0.2.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.2_exists_data/DirectSubunits/U0.2.1_exists_three_term_free` |
| U0.3 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms` |
| U0.3.1 | 1 | `RHUnits/U0_riemannHypothesis/IndirectSubunits/U0.3.1_seesaw` |
| U0.3.1.1 | 1 | `RHUnits/U0_riemannHypothesis/IndirectSubunits/U0.3.1_seesaw/DirectSubunits/U0.3.1.1_exists_isAdmissibleComb_reducedVacuum` |
| U0.3.1.2 | 1 | `RHUnits/U0_riemannHypothesis/IndirectSubunits/U0.3.1_seesaw/DirectSubunits/U0.3.1.2_unfoldStage_even` |
| U0.3.1.3 | 1 | `RHUnits/U0_riemannHypothesis/IndirectSubunits/U0.3.1_seesaw/DirectSubunits/U0.3.1.3_exists_isAdmissibleComb_unfolding` |
| U0.3.1.3.1 | 2 | `RHUnits/U0_riemannHypothesis/IndirectSubunits/U0.3.1_seesaw/DirectSubunits/U0.3.1.3_exists_isAdmissibleComb_unfolding/DirectSubunits/U0.3.1.3.1_exists_stage_cut` |
| U0.3.1.3.1.1 | 1 | `RHUnits/U0_riemannHypothesis/IndirectSubunits/U0.3.1_seesaw/DirectSubunits/U0.3.1.3_exists_isAdmissibleComb_unfolding/DirectSubunits/U0.3.1.3.1_exists_stage_cut/DirectSubunits/U0.3.1.3.1.1_hasNearLines_of_unfoldStage_ne_zero` |
| U0.3.2 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.2_weylNormSq_Bmu_le` |
| U0.3.2.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.2_weylNormSq_Bmu_le/DirectSubunits/U0.3.2.1_norm_jet_le_of_isAdmissibleComb` |
| U0.3.2.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.2_weylNormSq_Bmu_le/DirectSubunits/U0.3.2.1_norm_jet_le_of_isAdmissibleComb/DirectSubunits/U0.3.2.1.1_exists_semilinear_isJetConjugate` |
| U0.3.2.1.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.2_weylNormSq_Bmu_le/DirectSubunits/U0.3.2.1_norm_jet_le_of_isAdmissibleComb/DirectSubunits/U0.3.2.1.1_exists_semilinear_isJetConjugate/DirectSubunits/U0.3.2.1.1.1_exists_isJetConjugate_generator` |
| U0.3.2.1.1.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.2_weylNormSq_Bmu_le/DirectSubunits/U0.3.2.1_norm_jet_le_of_isAdmissibleComb/DirectSubunits/U0.3.2.1.1_exists_semilinear_isJetConjugate/DirectSubunits/U0.3.2.1.1.1_exists_isJetConjugate_generator/DirectSubunits/U0.3.2.1.1.1.1_exists_finitePart_of_isTightFrame` |
| U0.3.3 | 5 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.3_exists_indexDvd_Bmu_divisible` |
| U0.3.3.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.3_exists_indexDvd_Bmu_divisible/DirectSubunits/U0.3.3.1_gaugeLe_Bmu_at_N` |
| U0.3.3.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.3_exists_indexDvd_Bmu_divisible/DirectSubunits/U0.3.3.1_gaugeLe_Bmu_at_N/DirectSubunits/U0.3.3.1.1_chain₂_pairTranslates_eq_smul_chain` |
| U0.3.3.2 | 2 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.3_exists_indexDvd_Bmu_divisible/DirectSubunits/U0.3.3.2_gaugeLe_markOperator_pow` |
| U0.3.3.2.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.3_exists_indexDvd_Bmu_divisible/DirectSubunits/U0.3.3.2_gaugeLe_markOperator_pow/DirectSubunits/U0.3.3.2.1_mem_raises` |
| U0.3.3.2.1.1 | 2 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.3_exists_indexDvd_Bmu_divisible/DirectSubunits/U0.3.3.2_gaugeLe_markOperator_pow/DirectSubunits/U0.3.3.2.1_mem_raises/DirectSubunits/U0.3.3.2.1.1_norm_schurJet_le` |
| U0.3.3.2.2 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.3_exists_indexDvd_Bmu_divisible/DirectSubunits/U0.3.3.2_gaugeLe_markOperator_pow/DirectSubunits/U0.3.3.2.2_exists_hecke_transfer` |
| U0.3.3.3 | 2 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.3_exists_indexDvd_Bmu_divisible/DirectSubunits/U0.3.3.3_hasType_markOperator` |
| U0.3.3.3.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.3_exists_indexDvd_Bmu_divisible/DirectSubunits/U0.3.3.3_hasType_markOperator/DirectSubunits/U0.3.3.3.1_hasType_twisted_hecke` |
| U0.3.3.3.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.3_exists_indexDvd_Bmu_divisible/DirectSubunits/U0.3.3.3_hasType_markOperator/DirectSubunits/U0.3.3.3.1_hasType_twisted_hecke/DirectSubunits/U0.3.3.3.1.1_exists_depth_factorization` |
| U0.3.3.3.1.2 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.3_exists_indexDvd_Bmu_divisible/DirectSubunits/U0.3.3.3_hasType_markOperator/DirectSubunits/U0.3.3.3.1_hasType_twisted_hecke/DirectSubunits/U0.3.3.3.1.2_exists_projector` |
| U0.3.3.3.1.2.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.3_exists_indexDvd_Bmu_divisible/DirectSubunits/U0.3.3.3_hasType_markOperator/DirectSubunits/U0.3.3.3.1_hasType_twisted_hecke/DirectSubunits/U0.3.3.3.1.2_exists_projector/DirectSubunits/U0.3.3.3.1.2.1_exists_mean` |
| U0.3.3.3.1.2.2 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.3_exists_indexDvd_Bmu_divisible/DirectSubunits/U0.3.3.3_hasType_markOperator/DirectSubunits/U0.3.3.3.1_hasType_twisted_hecke/DirectSubunits/U0.3.3.3.1.2_exists_projector/DirectSubunits/U0.3.3.3.1.2.2_pow_dvd_coeff_conj_frobOperator` |
| U0.3.3.3.1.3 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.3_exists_indexDvd_Bmu_divisible/DirectSubunits/U0.3.3.3_hasType_markOperator/DirectSubunits/U0.3.3.3.1_hasType_twisted_hecke/DirectSubunits/U0.3.3.3.1.3_index_mul_finrank_excessCond_le` |
| U0.3.3.3.1.3.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.3_exists_indexDvd_Bmu_divisible/DirectSubunits/U0.3.3.3_hasType_markOperator/DirectSubunits/U0.3.3.3.1_hasType_twisted_hecke/DirectSubunits/U0.3.3.3.1.3_index_mul_finrank_excessCond_le/DirectSubunits/U0.3.3.3.1.3.1_finrank_excessCond_le_volume` |
| U0.3.3.3.1.3.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.3_exists_indexDvd_Bmu_divisible/DirectSubunits/U0.3.3.3_hasType_markOperator/DirectSubunits/U0.3.3.3.1_hasType_twisted_hecke/IndirectSubunits/U0.3.3.3.1.3.1.1_root_lemma` |
| U0.3.3.3.1.3.2 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.3_exists_indexDvd_Bmu_divisible/DirectSubunits/U0.3.3.3_hasType_markOperator/DirectSubunits/U0.3.3.3.1_hasType_twisted_hecke/DirectSubunits/U0.3.3.3.1.3_index_mul_finrank_excessCond_le/DirectSubunits/U0.3.3.3.1.3.2_prod_mul_volume_inter_slab` |
| U0.3.3.3.1.4 | 2 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.3_short_forms/DirectSubunits/U0.3.3_exists_indexDvd_Bmu_divisible/DirectSubunits/U0.3.3.3_hasType_markOperator/DirectSubunits/U0.3.3.3.1_hasType_twisted_hecke/DirectSubunits/U0.3.3.3.1.4_sum_finrank_deepForms_le` |
| U0.4 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.4_enough_forms` |
| U0.4.1 | 1 | `RHUnits/U0_riemannHypothesis/IndirectSubunits/U0.4.1_exists_translate_finrank_comap_le` |
| U0.4.1.1 | 1 | `RHUnits/U0_riemannHypothesis/IndirectSubunits/U0.4.1_exists_translate_finrank_comap_le/DirectSubunits/U0.4.1.1_sum_le_of_positive_type` |
| U0.4.1.1.1 | 1 | `RHUnits/U0_riemannHypothesis/IndirectSubunits/U0.4.1_exists_translate_finrank_comap_le/DirectSubunits/U0.4.1.1_sum_le_of_positive_type/DirectSubunits/U0.4.1.1.1_energy_fixingSet_le` |
| U0.4.1.1.1.1 | 3 | `RHUnits/U0_riemannHypothesis/IndirectSubunits/U0.4.1_exists_translate_finrank_comap_le/DirectSubunits/U0.4.1.1_sum_le_of_positive_type/DirectSubunits/U0.4.1.1.1_energy_fixingSet_le/DirectSubunits/U0.4.1.1.1.1_energy_le_of_linkEnergy_le` |
| U0.4.1.1.1.2 | 1 | `RHUnits/U0_riemannHypothesis/IndirectSubunits/U0.4.1_exists_translate_finrank_comap_le/DirectSubunits/U0.4.1.1_sum_le_of_positive_type/DirectSubunits/U0.4.1.1.1_energy_fixingSet_le/DirectSubunits/U0.4.1.1.1.2_exists_finite_sieveSystem` |
| U0.4.1.1.1.3 | 1 | `RHUnits/U0_riemannHypothesis/IndirectSubunits/U0.4.1_exists_translate_finrank_comap_le/DirectSubunits/U0.4.1.1_sum_le_of_positive_type/DirectSubunits/U0.4.1.1.1_energy_fixingSet_le/DirectSubunits/U0.4.1.1.1.3_sum_blocks_le_topKernel` |
| U0.4.2 | 1 | `RHUnits/U0_riemannHypothesis/IndirectSubunits/U0.4.2_finrank_rows_le_mass` |
| U0.4.2.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.3_heightLe_liftVolume_ratio/DirectSubunits/U0.5.3.1_exists_comparison_forms/DirectSubunits/U0.4.2.1_finrank_rows_eq_finrank_goodForms` |
| U0.5 | 2 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long` |
| U0.5.1 | 3 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily` |
| U0.5.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.1_exists_row_for_all_twists` |
| U0.5.1.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.1_exists_row_for_all_twists/DirectSubunits/U0.5.1.1.1_isRow` |
| U0.5.1.2 | 2 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.2_exists_mFoldTwist_selmerLengthLe` |
| U0.5.1.2.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.2_exists_mFoldTwist_selmerLengthLe/DirectSubunits/U0.5.1.2.1_eventually_isBalanced` |
| U0.5.1.2.2 | 5 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.2_exists_mFoldTwist_selmerLengthLe/DirectSubunits/U0.5.1.2.2_exists_isIntegralMeasure` |
| U0.5.1.2.3 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.2_exists_mFoldTwist_selmerLengthLe/DirectSubunits/U0.5.1.2.3_exists_anticyclotomic_twist` |
| U0.5.1.2.3.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.2_exists_mFoldTwist_selmerLengthLe/DirectSubunits/U0.5.1.2.3_exists_anticyclotomic_twist/DirectSubunits/U0.5.1.2.3.1_exists_isPencil` |
| U0.5.1.2.3.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.2_exists_mFoldTwist_selmerLengthLe/DirectSubunits/U0.5.1.2.3_exists_anticyclotomic_twist/DirectSubunits/U0.5.1.2.3.1_exists_isPencil/DirectSubunits/U0.5.1.2.3.1.1_length_le_of_unseen_class` |
| U0.5.1.2.3.1.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.2_exists_mFoldTwist_selmerLengthLe/DirectSubunits/U0.5.1.2.3_exists_anticyclotomic_twist/DirectSubunits/U0.5.1.2.3.1_exists_isPencil/DirectSubunits/U0.5.1.2.3.1.1_length_le_of_unseen_class/DirectSubunits/U0.5.1.2.3.1.1.1_card_le_torsion_of_isotropic` |
| U0.5.1.2.3.2 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.2_exists_mFoldTwist_selmerLengthLe/DirectSubunits/U0.5.1.2.3_exists_anticyclotomic_twist/DirectSubunits/U0.5.1.2.3.2_length_le_of_drop_ties` |
| U0.5.1.2.3.3 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.2_exists_mFoldTwist_selmerLengthLe/DirectSubunits/U0.5.1.2.3_exists_anticyclotomic_twist/DirectSubunits/U0.5.1.2.3.3_exists_roots_of_unity_ellVal_le` |
| U0.5.1.3 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.3_denominatorLe_rowBudget` |
| U0.5.1.3.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.3_denominatorLe_rowBudget/DirectSubunits/U0.5.1.3.1_exists_isPrimeTriangle` |
| U0.5.1.3.2 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.3_denominatorLe_rowBudget/DirectSubunits/U0.5.1.3.2_ribet_columns` |
| U0.5.1.3.2.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.3_denominatorLe_rowBudget/DirectSubunits/U0.5.1.3.2_ribet_columns/DirectSubunits/U0.5.1.3.2.1_ribet_first_order` |
| U0.5.1.3.2.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.3_denominatorLe_rowBudget/DirectSubunits/U0.5.1.3.2_ribet_columns/DirectSubunits/U0.5.1.3.2.1_ribet_first_order/DirectSubunits/U0.5.1.3.2.1.1_exists_ribet_element_cramer` |
| U0.5.1.3.2.1.2 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.3_denominatorLe_rowBudget/DirectSubunits/U0.5.1.3.2_ribet_columns/DirectSubunits/U0.5.1.3.2.1_ribet_first_order/DirectSubunits/U0.5.1.3.2.1.2_exists_mem_fittingIdeal_block` |
| U0.5.1.3.2.2 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.3_denominatorLe_rowBudget/DirectSubunits/U0.5.1.3.2_ribet_columns/DirectSubunits/U0.5.1.3.2.2_sum_blockLoss_le` |
| U0.5.1.3.2.2.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.3_denominatorLe_rowBudget/DirectSubunits/U0.5.1.3.2_ribet_columns/DirectSubunits/U0.5.1.3.2.2_sum_blockLoss_le/DirectSubunits/U0.5.1.3.2.2.1_relLength_obeyingCocycles_le` |
| U0.5.1.3.2.2.2 | 2 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.3_denominatorLe_rowBudget/DirectSubunits/U0.5.1.3.2_ribet_columns/DirectSubunits/U0.5.1.3.2.2_sum_blockLoss_le/DirectSubunits/U0.5.1.3.2.2.2_block_defect_le_at_place` |
| U0.5.1.3.2.2.2.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.3_denominatorLe_rowBudget/DirectSubunits/U0.5.1.3.2_ribet_columns/DirectSubunits/U0.5.1.3.2.2_sum_blockLoss_le/DirectSubunits/U0.5.1.3.2.2.2_block_defect_le_at_place/DirectSubunits/U0.5.1.3.2.2.2.1_tame_types_exponent` |
| U0.5.1.3.2.2.2.2 | 3 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.3_denominatorLe_rowBudget/DirectSubunits/U0.5.1.3.2_ribet_columns/DirectSubunits/U0.5.1.3.2.2_sum_blockLoss_le/DirectSubunits/U0.5.1.3.2.2.2_block_defect_le_at_place/DirectSubunits/U0.5.1.3.2.2.2.2_crystalline_defect_le` |
| U0.5.1.3.2.2.2.2.1 | 2 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.3_denominatorLe_rowBudget/DirectSubunits/U0.5.1.3.2_ribet_columns/DirectSubunits/U0.5.1.3.2.2_sum_blockLoss_le/DirectSubunits/U0.5.1.3.2.2.2_block_defect_le_at_place/DirectSubunits/U0.5.1.3.2.2.2.2_crystalline_defect_le/DirectSubunits/U0.5.1.3.2.2.2.2.1_scaledCupBounds_of_points_at_cuts` |
| U0.5.1.3.2.2.2.2.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.3_denominatorLe_rowBudget/DirectSubunits/U0.5.1.3.2_ribet_columns/DirectSubunits/U0.5.1.3.2.2_sum_blockLoss_le/DirectSubunits/U0.5.1.3.2.2.2_block_defect_le_at_place/DirectSubunits/U0.5.1.3.2.2.2.2_crystalline_defect_le/DirectSubunits/U0.5.1.3.2.2.2.2.1_scaledCupBounds_of_points_at_cuts/DirectSubunits/U0.5.1.3.2.2.2.2.1.1_of_isSafe` |
| U0.5.1.3.2.2.2.2.1.2 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.3_denominatorLe_rowBudget/DirectSubunits/U0.5.1.3.2_ribet_columns/DirectSubunits/U0.5.1.3.2.2_sum_blockLoss_le/DirectSubunits/U0.5.1.3.2.2.2_block_defect_le_at_place/DirectSubunits/U0.5.1.3.2.2.2.2_crystalline_defect_le/DirectSubunits/U0.5.1.3.2.2.2.2.1_scaledCupBounds_of_points_at_cuts/DirectSubunits/U0.5.1.3.2.2.2.2.1.2_isSafe_of_exponents` |
| U0.5.1.3.2.2.2.2.2 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.3_denominatorLe_rowBudget/DirectSubunits/U0.5.1.3.2_ribet_columns/DirectSubunits/U0.5.1.3.2.2_sum_blockLoss_le/DirectSubunits/U0.5.1.3.2.2.2_block_defect_le_at_place/DirectSubunits/U0.5.1.3.2.2.2.2_crystalline_defect_le/DirectSubunits/U0.5.1.3.2.2.2.2.2_scaledCupBounds_of_cut_windows` |
| U0.5.1.3.2.2.2.2.2.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.3_denominatorLe_rowBudget/DirectSubunits/U0.5.1.3.2_ribet_columns/DirectSubunits/U0.5.1.3.2.2_sum_blockLoss_le/DirectSubunits/U0.5.1.3.2.2.2_block_defect_le_at_place/DirectSubunits/U0.5.1.3.2.2.2.2_crystalline_defect_le/DirectSubunits/U0.5.1.3.2.2.2.2.2_scaledCupBounds_of_cut_windows/DirectSubunits/U0.5.1.3.2.2.2.2.2.1_pointsOver_nonempty_of_long_gap` |
| U0.5.1.3.2.2.2.2.3 | 2 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.3_denominatorLe_rowBudget/DirectSubunits/U0.5.1.3.2_ribet_columns/DirectSubunits/U0.5.1.3.2.2_sum_blockLoss_le/DirectSubunits/U0.5.1.3.2.2.2_block_defect_le_at_place/DirectSubunits/U0.5.1.3.2.2.2.2_crystalline_defect_le/DirectSubunits/U0.5.1.3.2.2.2.2.3_few_low_jumps` |
| U0.5.1.3.2.2.2.2.3.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.3_denominatorLe_rowBudget/DirectSubunits/U0.5.1.3.2_ribet_columns/DirectSubunits/U0.5.1.3.2.2_sum_blockLoss_le/DirectSubunits/U0.5.1.3.2.2.2_block_defect_le_at_place/DirectSubunits/U0.5.1.3.2.2.2.2_crystalline_defect_le/DirectSubunits/U0.5.1.3.2.2.2.2.3_few_low_jumps/DirectSubunits/U0.5.1.3.2.2.2.2.3.1_exists_relLength_deepConstants_le` |
| U0.5.1.3.2.2.2.2.3.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.3_denominatorLe_rowBudget/DirectSubunits/U0.5.1.3.2_ribet_columns/DirectSubunits/U0.5.1.3.2.2_sum_blockLoss_le/DirectSubunits/U0.5.1.3.2.2.2_block_defect_le_at_place/DirectSubunits/U0.5.1.3.2.2.2.2_crystalline_defect_le/DirectSubunits/U0.5.1.3.2.2.2.2.3_few_low_jumps/DirectSubunits/U0.5.1.3.2.2.2.2.3.1_exists_relLength_deepConstants_le/DirectSubunits/U0.5.1.3.2.2.2.2.3.1.1_relLength_deepConstants_le` |
| U0.5.1.3.2.3 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.3_denominatorLe_rowBudget/DirectSubunits/U0.5.1.3.2_ribet_columns/DirectSubunits/U0.5.1.3.2.3_hasTriangleCost_tateTwist` |
| U0.5.1.3.3 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.3_denominatorLe_rowBudget/DirectSubunits/U0.5.1.3.3_exists_diagOp_mem_ellIntegralForms` |
| U0.5.1.3.3.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.1_exists_isFitFamily/DirectSubunits/U0.5.1.3_denominatorLe_rowBudget/DirectSubunits/U0.5.1.3.3_exists_diagOp_mem_ellIntegralForms/DirectSubunits/U0.5.1.3.3.1_exists_tie` |
| U0.5.2 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.2_volume_iota_eq_prod_liftVolume` |
| U0.5.2.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/IndirectSubunits/U0.5.2.1_exists_isTriangle` |
| U0.5.2.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/IndirectSubunits/U0.5.2.1.1_one_square` |
| U0.5.2.1.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/IndirectSubunits/U0.5.2.1.1_one_square/DirectSubunits/U0.5.2.1.1.1_exchange_theorem` |
| U0.5.2.1.1.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/IndirectSubunits/U0.5.2.1.1_one_square/DirectSubunits/U0.5.2.1.1.1_exchange_theorem/DirectSubunits/U0.5.2.1.1.1.1_exchange_of_partners` |
| U0.5.2.1.1.1.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/IndirectSubunits/U0.5.2.1.1_one_square/DirectSubunits/U0.5.2.1.1.1_exchange_theorem/DirectSubunits/U0.5.2.1.1.1.1_exchange_of_partners/DirectSubunits/U0.5.2.1.1.1.1.1_exists_stdExchange_top` |
| U0.5.2.1.1.1.1.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/IndirectSubunits/U0.5.2.1.1_one_square/DirectSubunits/U0.5.2.1.1.1_exchange_theorem/DirectSubunits/U0.5.2.1.1.1.2_exists_equalRankThetaRatio_value/DirectSubunits/U0.5.2.1.1.1.1.1.1_stdExchange_of_periods` |
| U0.5.2.1.1.1.1.1.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/IndirectSubunits/U0.5.2.1.1_one_square/DirectSubunits/U0.5.2.1.1.1_exchange_theorem/DirectSubunits/U0.5.2.1.1.1.2_exists_equalRankThetaRatio_value/DirectSubunits/U0.5.2.1.1.1.1.1.1_stdExchange_of_periods/DirectSubunits/U0.5.2.1.1.1.1.1.1.1_apply_stdColDatum_eq_zero` |
| U0.5.2.1.1.1.1.1.1.2 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/IndirectSubunits/U0.5.2.1.1_one_square/DirectSubunits/U0.5.2.1.1.1_exchange_theorem/DirectSubunits/U0.5.2.1.1.1.2_exists_equalRankThetaRatio_value/DirectSubunits/U0.5.2.1.1.1.1.1.1_stdExchange_of_periods/DirectSubunits/U0.5.2.1.1.1.1.1.1.2_thetaTerm_stdDatum_spec` |
| U0.5.2.1.1.1.1.1.1.3 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/IndirectSubunits/U0.5.2.1.1_one_square/DirectSubunits/U0.5.2.1.1.1_exchange_theorem/DirectSubunits/U0.5.2.1.1.1.2_exists_equalRankThetaRatio_value/DirectSubunits/U0.5.2.1.1.1.1.1.1_stdExchange_of_periods/DirectSubunits/U0.5.2.1.1.1.1.1.1.3_centreCoeff_eq_zero_of_not_negative` |
| U0.5.2.1.1.1.1.1.2 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/IndirectSubunits/U0.5.2.1.1_one_square/DirectSubunits/U0.5.2.1.1.1_exchange_theorem/DirectSubunits/U0.5.2.1.1.1.2_exists_equalRankThetaRatio_value/DirectSubunits/U0.5.2.1.1.1.1.1.2_thetaLarge_eq_apply_one_of_even_rank` |
| U0.5.2.1.1.1.1.2 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/IndirectSubunits/U0.5.2.1.1_one_square/DirectSubunits/U0.5.2.1.1.1_exchange_theorem/DirectSubunits/U0.5.2.1.1.1.2_exists_equalRankThetaRatio_value/DirectSubunits/U0.5.2.1.1.1.1.2_exists_stdExchange_removing_planes` |
| U0.5.2.1.1.1.2 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/IndirectSubunits/U0.5.2.1.1_one_square/DirectSubunits/U0.5.2.1.1.1_exchange_theorem/DirectSubunits/U0.5.2.1.1.1.2_exists_equalRankThetaRatio_value` |
| U0.5.2.2 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.2_volume_iota_eq_prod_liftVolume/DirectSubunits/U0.5.2.2_occurringLabels_subsingleton` |
| U0.5.2.3 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.2_volume_iota_eq_prod_liftVolume/DirectSubunits/U0.5.2.3_trace_heckeOnGood_eq` |
| U0.5.3 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.3_heightLe_liftVolume_ratio` |
| U0.5.3.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.3_heightLe_liftVolume_ratio/DirectSubunits/U0.5.3.1_exists_comparison_forms` |
| U0.5.3.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.3_heightLe_liftVolume_ratio/DirectSubunits/U0.5.3.1_exists_comparison_forms/DirectSubunits/U0.5.3.1.1_cosetKernelSum_eq_fNatural` |
| U0.5.3.1.2 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.3_heightLe_liftVolume_ratio/DirectSubunits/U0.5.3.1_exists_comparison_forms/DirectSubunits/U0.5.3.1.2_inner_adjoint_comparisonForm` |
| U0.5.3.1.3 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.3_heightLe_liftVolume_ratio/DirectSubunits/U0.5.3.1_exists_comparison_forms/DirectSubunits/U0.5.3.1.3_finrank_rows_ne_zero` |
| U0.5.3.1.4 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.3_heightLe_liftVolume_ratio/DirectSubunits/U0.5.3.1_exists_comparison_forms/DirectSubunits/U0.5.3.1.4_eq_zero_of_integral_fNatural_tableTheta` |
| U0.5.3.1.5 | 2 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.3_heightLe_liftVolume_ratio/DirectSubunits/U0.5.3.1_exists_comparison_forms/DirectSubunits/U0.5.3.1.5_tableTheta_adjoint_eq_zero` |
| U0.5.3.1.6 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.3_heightLe_liftVolume_ratio/DirectSubunits/U0.5.3.1_exists_comparison_forms/DirectSubunits/U0.5.3.1.6_comparisonForm_mem_integralForms` |
| U0.5.3.1.7 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.3_heightLe_liftVolume_ratio/DirectSubunits/U0.5.3.1_exists_comparison_forms/DirectSubunits/U0.5.3.1.7_normSqAt_comparisonForm_le` |
| U0.5.3.1.7.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.3_heightLe_liftVolume_ratio/DirectSubunits/U0.5.3.1_exists_comparison_forms/IndirectSubunits/U0.5.3.1.7.1_lineMultiplier_integral_and_small` |
| U0.5.3.2 | 2 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.3_heightLe_liftVolume_ratio/DirectSubunits/U0.5.3.2_heightLe_inv_heckeValueProd_div` |
| U0.5.3.2.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.3_heightLe_liftVolume_ratio/DirectSubunits/U0.5.3.2_heightLe_inv_heckeValueProd_div/DirectSubunits/U0.5.3.2.1_heightLe_norm_trivialLift_sq` |
| U0.5.3.2.2 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.3_heightLe_liftVolume_ratio/DirectSubunits/U0.5.3.2_heightLe_inv_heckeValueProd_div/DirectSubunits/U0.5.3.2.2_depth_indicator_jet` |
| U0.5.3.2.2.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.3_heightLe_liftVolume_ratio/DirectSubunits/U0.5.3.2_heightLe_inv_heckeValueProd_div/DirectSubunits/U0.5.3.2.2_depth_indicator_jet/DirectSubunits/U0.5.3.2.2.1_katz_divisibility_limit` |
| U0.5.3.2.2.2 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.3_heightLe_liftVolume_ratio/DirectSubunits/U0.5.3.2_heightLe_inv_heckeValueProd_div/DirectSubunits/U0.5.3.2.2_depth_indicator_jet/DirectSubunits/U0.5.3.2.2.2_exists_isFrobPacking` |
| U0.5.3.2.2.3 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.3_heightLe_liftVolume_ratio/DirectSubunits/U0.5.3.2_heightLe_inv_heckeValueProd_div/DirectSubunits/U0.5.3.2.2_depth_indicator_jet/DirectSubunits/U0.5.3.2.2.3_exists_hasLargeSplit_of_pairs` |
| U0.5.3.2.2.3.1 | 1 | `RHUnits/U0_riemannHypothesis/IndirectSubunits/U0.5.3.2.2.3.1_thetaProducts_normal_form` |
| U0.5.3.2.2.3.1.1 | 1 | `RHUnits/U0_riemannHypothesis/IndirectSubunits/U0.5.3.2.2.3.1_thetaProducts_normal_form/DirectSubunits/U0.5.3.2.2.3.1.1_exists_formal_parameter` |
| U0.5.3.2.3 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.3_heightLe_liftVolume_ratio/DirectSubunits/U0.5.3.2_heightLe_inv_heckeValueProd_div/DirectSubunits/U0.5.3.2.3_exists_test_form_inner_kernelForm` |
| U0.5.3.2.3.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.3_heightLe_liftVolume_ratio/IndirectSubunits/U0.5.3.2.3.1_stdClassSum_period_eq_zero` |
| U0.5.3.2.3.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.3_heightLe_liftVolume_ratio/IndirectSubunits/U0.5.3.2.3.1_stdClassSum_period_eq_zero/DirectSubunits/U0.5.3.2.3.1.1_descentsVanish_hypSum` |
| U0.5.3.2.3.1.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.3_heightLe_liftVolume_ratio/IndirectSubunits/U0.5.3.2.3.1_stdClassSum_period_eq_zero/DirectSubunits/U0.5.3.2.3.1.1_descentsVanish_hypSum/DirectSubunits/U0.5.3.2.3.1.1.1_descentsVanish_of_reflectionSum` |
| U0.5.3.2.3.1.1.2 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.3_heightLe_liftVolume_ratio/IndirectSubunits/U0.5.3.2.3.1_stdClassSum_period_eq_zero/DirectSubunits/U0.5.3.2.3.1.1_descentsVanish_hypSum/DirectSubunits/U0.5.3.2.3.1.1.2_descentsVanish_add_planes` |
| U0.5.4 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.4_heightLe_volume_rows` |
| U0.5.4.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.4_heightLe_volume_rows/DirectSubunits/U0.5.4.1_crude_rows` |
| U0.5.4.1.1 | 2 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.4_heightLe_volume_rows/DirectSubunits/U0.5.4.1_crude_rows/DirectSubunits/U0.5.4.1.1_exists_isTidy_integral_eq_gridPeriod` |
| U0.5.4.1.1.1 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.4_heightLe_volume_rows/DirectSubunits/U0.5.4.1_crude_rows/DirectSubunits/U0.5.4.1.1_exists_isTidy_integral_eq_gridPeriod/DirectSubunits/U0.5.4.1.1.1_eq_zero_of_orthogonal_gridLevelForms` |
| U0.5.4.1.2 | 4 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.4_heightLe_volume_rows/DirectSubunits/U0.5.4.1_crude_rows/DirectSubunits/U0.5.4.1.2_gridPeriod_climb` |
| U0.5.4.1.3 | 1 | `RHUnits/U0_riemannHypothesis/DirectSubunits/U0.5_integral_forms_long/DirectSubunits/U0.5.4_heightLe_volume_rows/DirectSubunits/U0.5.4.1_crude_rows/DirectSubunits/U0.5.4.1.3_exists_mul_endPeriod_mem_embValRing` |

Placement rules (METHOD.md 4.1/4.3): unit theorems (`record.theorems`) and their `shell` rows go to the unit's `ThisUnitProof.lean`; `theorem_library`/`definition_library`/`bookkeeping` rows go to Library/Definitions/Bookkeeping; other reachable definitions go to Definitions; other reachable theorems follow their users (lowest bottom destination among them, or the one unit using them); unreachable pieces go to unused/; comment runs travel with the next declaration of their file; global attribute commands go with their target. A unit used by one unit sits in its DirectSubunits/; a unit used by several sits in the DirectSubunits/ of the user that lies above all others, else in the IndirectSubunits/ of the users' nearest common ancestor. Folder names are `<unit id>_<last component of the unit theorem>`; ids are the store's unit ids.

Lean constraints: the project has one `private` declaration (kept in the file of its only user, see private_ok) and no global notation. Auxiliary declarations (equation lemmas, `match_`/`proof_` helpers, structure projections, instances generated by `deriving`) are inside their main declaration's block and move with it. The scope in effect at each block (namespaces, sections, `open`, `variable`, `include`/`omit`, `universe`, `set_option`, `seal`, local attributes and erased attributes, local `grind_pattern`) is reproduced verbatim. Global attribute/`export` commands are placed with their target and every later piece that uses the target imports them; `scoped` attributes are imported by every piece that opens their namespace; `open X` of a project namespace X imports a file declaring in X.

Dependencies used for imports and reachability: proof-term edges of the map; every identifier Lean itself resolved in the source (`.ilean` references, which include `simp [..]` arguments, field notation and `variable` binders); and uses that leave no trace in either — coercion instances (every later piece that sees them), `@[simp]` lemmas proved by `rfl` and `@[simps]` projections (later simp-using pieces of their file, or elsewhere when they mention the lemma's namespace), instances declared before a `variable` line, global attributes (on external declarations: everything after them; on project declarations: users of the targets and later pieces of the file running the matching tactic). A file that is imported by another file takes no later pieces ("sealing"), so every file sees only what preceded it in the original order — no extra simp lemmas or instances.

## 3. Declarations that could not be placed as the rules ask, and why

Every declaration has a place (nothing is left out); no import cycle arose.

### invisible_term_dep_dropped (1)

Dependency edges of the map that point forward in the source (the map folds a generated declaration into the wrong source declaration); ignored.

- Lib/Adelic/Adeles/CoprimeValuation.lean:31 ['FinPlace'] -> Lib/Adelic/Adeles/CoprimeValuation.lean:138 ['FinPlace.comap']

### open_unknown (28)

`open X` where X could not be resolved to a project or Mathlib namespace by the simple resolver (nested relative opens of Mathlib namespaces); no import is needed for those.

- Lib/Adelic/Adeles/IdeleHilbert90.lean: open fundamentalCone
- Lib/DiscreteSeries/CuspKernel/SchurOrthogonality.lean: open simpleFunc
- Lib/Cohomology/Etale/Defs.lean: open Ext
- Lib/Shimura/Uniformisation/HolomorphicFamily.lean: open OverMorphism
- Lib/General/Geometry/SeparatingPoints.lean: open equalizer
- Lib/Shimura/AbelianScheme/ThetaFamily.lean: open OverMorphism
- Lib/Cohomology/Etale/BijectiveComparisons.lean: open Ext
- Lib/Cohomology/Etale/FilteredColimits.lean: open colimit
- Lib/Cohomology/Etale/AcyclicTests.lean: open colimit
- Lib/Cohomology/Etale/AcyclicTests.lean: open Concrete
- Lib/Cohomology/Etale/Partitions.lean: open biprod
- Lib/Cohomology/Etale/ContinuityAtlas.lean: open IsLimit
- Lib/Cohomology/Etale/ContinuityAtlas.lean: open colimit
- Lib/Cohomology/Etale/ContinuityAtlas.lean: open essImage
- Lib/Cohomology/Etale/ContinuityAtlas.lean: open FilteredColimit
- Lib/Cohomology/Hodge/CupProduct.lean: open Ext
- Lib/Cohomology/Etale/ClosedClasses.lean: open Splitting
- Lib/General/Geometry/ProperSchemes.lean: open terminal
- Lib/General/Geometry/ProperSchemes.lean: open Cofan.IsColimit
- Lib/General/Geometry/ProperAtlas.lean: open pullback
- Lib/Cohomology/Hodge/GrothendieckSymbol.lean: open Ext
- Lib/General/Geometry/Lefschetz.lean: open pullback
- Lib/General/Geometry/Lefschetz.lean: open OverMorphism
- Lib/Shimura/ThetaModuli/FlatClosure.lean: open pullback
- Lib/Shimura/Deformation/TangentBound.lean: open OverMorphism
- New/Lift/SparseThickLetters.lean: open JumpLattice
- New/Lift/SparseThickLetters.lean: open PairingSide
- New/Lift/ExponentTheorems.lean: open JumpLattice

### library_conflict (28)

Coverage rows of different units put the same declaration in different libraries; the global `library_names` entry decides, else the lowest of Definitions < Library < Bookkeeping.

- Lib/Weil/CompactLift/BranchingPeriod.lean:37 ['pairWeilFinite', 'pairWeilFinite_apply_apply_coe']: ['Bookkeeping', 'Definitions'] -> Definitions
- Lib/ClassField/Places/GaloisDefs.lean:14 ['instCharZeroΩ', 'instFieldΩ', 'instIsAlgClosedΩ']: ['Bookkeeping', 'Definitions'] -> Definitions
- Lib/Weil/DualPair/Kronecker.lean:22 ['U.kron', 'U.val_kron_apply_coe']: ['Bookkeeping', 'Definitions'] -> Definitions
- New/Rows/ComparisonForms.lean:64 ['comparisonForm', 'comparisonForm_apply']: ['Bookkeeping', 'Definitions'] -> Definitions
- New/Selmer/RibetCramer.lean:14 ['blockFlattenAlgEquiv', 'blockFlattenAlgEquiv_apply']: ['Bookkeeping', 'Definitions'] -> Definitions
- New/Selmer/Corepresentable.lean:208 ['pointChar', 'pointChar_apply']: ['Bookkeeping', 'Definitions'] -> Definitions
- Lib/General/NumberTheory/Valuation.lean:26 ['ellVal_le_iff', 'ellVal_le_iff']: ['Bookkeeping', 'Library'] -> Bookkeeping
- Lib/General/NumberTheory/Valuation.lean:39 ['ellVal_pow', 'ellVal_pow']: ['Bookkeeping', 'Library'] -> Library
- Lib/Weil/Fock/FockTensor.lean:183 ['blockU', 'val_blockU_apply_coe']: ['Bookkeeping', 'Definitions'] -> Definitions
- Lib/Adelic/Adeles/ExtensionByZero.lean:15 ['evalPlaces', 'evalPlaces_apply']: ['Bookkeeping', 'Definitions'] -> Definitions
- Lib/General/Measure/Place.lean:18 ['Place.ae_isUnit', 'Place.continuous_psi', 'Place.md']: ['Definitions', 'Library'] -> Definitions
- Lib/Adelic/Witt/SpaceOperations.lean:108 ['blockGL', 'val_blockGL_apply']: ['Bookkeeping', 'Definitions'] -> Definitions
- Lib/GLn/SchurModule/SchurOrthogonality.lean:20 ['algFormCoeff', 'algFormCoeff_apply']: ['Bookkeeping', 'Definitions'] -> Definitions
- Lib/General/NumberTheory/QuadField.lean:56 ['QuadField.sqrtNegD', 'QuadField.sqrtNegD_coe']: ['Bookkeeping', 'Definitions'] -> Definitions
- New/Data/Different.lean:39 ['Parameters.instNeZeroNatTowerDeg', 'towerDeg']: ['Bookkeeping', 'Definitions'] -> Definitions
- New/Data/Different.lean:66 ['Parameters.Mω', 'Parameters.instNeZeroNatMω']: ['Bookkeeping', 'Definitions'] -> Definitions
- New/Data/Different.lean:77 ['Parameters.E', 'Parameters.instAlgebraSubtypeComplexMemIntermediateFieldRatKE', 'Parameters.instFieldE']: ['Bookkeeping', 'Definitions'] -> Definitions
- New/Data/AdmissibleData.lean:60 ['Data.E', 'Data.instCharZeroE', 'Data.instIsCMFieldE']: ['Bookkeeping', 'Definitions'] -> Definitions
- New/Data/AdmissibleData.lean:123 ['Data.gProd', 'Data.instNeZeroNatGProd']: ['Bookkeeping', 'Definitions'] -> Definitions
- New/Seesaw/IndexTypes.lean:224 ['Data.hasWeight_liftChar', 'Data.hasWeight_liftChar']: ['Bookkeeping', 'Library'] -> Library
- New/Data/ChosenPlaceLevels.lean:34 ['Data.chosenGroupOrder', 'Data.instNeZeroNatChosenGroupOrder']: ['Bookkeeping', 'Definitions'] -> Definitions
- New/Exchange/CrudeModularData.lean:37 ['Data.liftKernel', 'Data.liftKernel_ω']: ['Bookkeeping', 'Definitions'] -> Definitions
- Lib/Weil/MixedModel/NameWeilAction.lean:91 ['Std.map_integrated', 'Std.map_integrated']: ['Bookkeeping', 'Library'] -> Bookkeeping
- New/TwistedHecke/TwistingData.lean:53 ['TwistingData.letterMatrix', 'TwistingData.letterMatrix_apply']: ['Bookkeeping', 'Definitions'] -> Definitions
- New/TwistedHecke/TwistingData.lean:76 ['TwistingData.rootVar', 'TwistingData.rootVar_fst', 'TwistingData.rootVar_snd']: ['Bookkeeping', 'Definitions'] -> Definitions
- Lib/Weil/MixedModel/ZeroTerm.lean:32 ['G.mat_preserves_stdForm', 'G.mat_preserves_stdForm']: ['Bookkeeping', 'Library'] -> Bookkeeping
- New/TwistedHecke/InterlacingCone.lean:12 ['permStep', 'permStep_apply']: ['Bookkeeping', 'Definitions'] -> Definitions
- New/Filling/Setup.lean:97 ['Filling.Classes', 'Filling.instNonemptyClasses']: ['Bookkeeping', 'Definitions'] -> Definitions

### shell_shared (16)

Declarations marked `shell` (absorbed) by several units, or by a unit and also put in a library by another unit: placed in the bottom layer.

- ['Data.ramifiedColumns_fill_rows']: shell in ['U0.4', 'U0.5.3.1.3'] -> Library
- ['Data.scaledInclusion']: shell in ['U0.3', 'U0.4'] -> Definitions
- ['Data.projectedPoincare']: shell in ['U0.3', 'U0.4'], library ['Definitions'] -> Definitions
- ['Data.integralRamified']: shell in ['U0.3'], library ['Definitions'] -> Definitions
- ['Data.IndexLe']: shell in ['U0.3'], library ['Definitions'] -> Definitions
- ['lineScale']: shell in ['U0.5.3.1.6', 'U0.5.3.1.7'], library ['Definitions'] -> Definitions
- ['comparisonForm']: shell in ['U0.5.3.1.6', 'U0.5.3.1.7'], library ['Bookkeeping', 'Definitions'] -> Definitions
- ['Lift.KummerChart.PairingSide.SidePairing.scaledCupBounds_of_killsCokernel']: shell in ['U0.5.1.3.2.2.2.2.3'], library ['Library'] -> Library
- ['Parameters.c']: shell in ['U0.3.2.1.1'], library ['Definitions'] -> Definitions
- ['Parameters.vacuumScale']: shell in ['U0.3.2.1.1'], library ['Definitions'] -> Definitions
- ['Parameters.intVacuum']: shell in ['U0.3.2.1.1'], library ['Definitions'] -> Definitions
- ['Parameters.kappa₀_ne_zero']: shell in ['U0.3.2.1.1'], library ['Bookkeeping'] -> Bookkeeping
- ['Parameters.norm_intVacuum_le']: shell in ['U0.3.2.1.1'], library ['Library'] -> Library
- ['Parameters.exists_intVacuum_ne_zero']: shell in ['U0.3.2.1.1'], library ['Library'] -> Library
- ['Data.iotaAtLevel_injective']: shell in ['U0.5.2'], library ['Library'] -> Library
- ['Data.hasRigidLabels_spaceW']: shell in ['U0.5.2'], library ['Library'] -> Library

### unit_theorem_also_library (5)

A unit theorem that another unit cites as a theorem-library entry; it stays in its unit.

- ['Data.finrank_rows_ne_zero'] (U0.5.3.1.3) also cited as ['Library']
- ['Parameters.exists_finitePart_of_isTightFrame'] (U0.3.2.1.1.1.1) also cited as ['Library']
- ['CMLattice.exists_formal_parameter'] (U0.5.3.2.2.3.1.1) also cited as ['Library']
- ['Parameters.exists_isJetConjugate_generator'] (U0.3.2.1.1.1) also cited as ['Library']
- ['Data.finrank_rows_eq_finrank_goodForms'] (U0.4.2.1) also cited as ['Library']

### reachable_only_via_attribute_command (1)

Reachable only through a global attribute command (e.g. `attribute [scoped grind] x`): placed in Library.

- ['firstCols_mul_invFirstRows']

### bottom_uses_unit_theorem (22)

A Definitions/Library/Bookkeeping declaration whose proof or body uses the theorem of a meaning unit. METHOD.md 4.3 says the bottom layer must not do this (such a library entry is not an obvious fact and should become a unit). The declaration stays in the bottom layer and its file imports the unit file; the import graph is still acyclic.

- ['Parameters.c'] (Definitions) uses unit theorem ['Parameters.exists_isJetConjugate_generator'] of U0.3.2.1.1.1
- ['Data.hasLogBound_varpi'] (Definitions) uses unit theorem ['Parameters.exists_isJetConjugate_generator'] of U0.3.2.1.1.1
- ['Data.instHasLogBoundBigOmegaSIteRealEqBoolTrueOfNatHMulNegLogX'] (Bookkeeping) uses unit theorem ['Parameters.exists_isJetConjugate_generator'] of U0.3.2.1.1.1
- ['Parameters.vacuumScale'] (Definitions) uses unit theorem ['Parameters.exists_isJetConjugate_generator'] of U0.3.2.1.1.1
- ['Parameters.norm_intVacuum_le'] (Library) uses unit theorem ['Parameters.exists_isJetConjugate_generator'] of U0.3.2.1.1.1
- ['Parameters.norm_jetSeries_le'] (Library) uses unit theorem ['Parameters.exists_finitePart_of_isTightFrame'] of U0.3.2.1.1.1.1
- ['exists_modKernel_integral_bound'] (Library) uses unit theorem ['Parameters.norm_jet_le_of_isAdmissibleComb'] of U0.3.2.1
- ['Data.iotaAtLevel_injective'] (Library) uses unit theorem ['Data.exists_isTriangle'] of U0.5.2.1
- ['Data.hasRigidLabels_spaceW'] (Library) uses unit theorem ['Data.occurringLabels_subsingleton'] of U0.5.2.2
- ['Filling.energy_compl_besselS_le'] (Library) uses unit theorem ['Filling.energy_le_of_linkEnergy_le'] of U0.4.1.1.1.1
- ['LValueData.map_trivialLift'] (Library) uses unit theorem ['Parameters.exists_semilinear_isJetConjugate'] of U0.3.2.1.1
- ['Data.Pair.norm_conj_intAlgPart_le'] (Library) uses unit theorem ['Parameters.norm_jet_le_of_isAdmissibleComb'] of U0.3.2.1
- ['explicit_matching'] (Library) uses unit theorem ['exchange_theorem'] of U0.5.2.1.1.1
- ['Data.mul_fNatural_mem_rapidOfLevel_and_hol'] (Library) uses unit theorem ['Data.cosetKernelSum_eq_fNatural'] of U0.5.3.1.1
- ['Data.ramifiedColumns_fill_rows'] (Library) uses unit theorem ['Filling.Fits.exists_translate_finrank_comap_le'] of U0.4.1
- ['Data.ramifiedColumns_fill_rows'] (Library) uses unit theorem ['Data.finrank_rows_le_mass'] of U0.4.2
- ['Data.scaledInclusion'] (Definitions) uses unit theorem ['Data.seesaw'] of U0.3.1
- ['Data.endPeriod_le'] (Library) uses unit theorem ['Parameters.norm_jet_le_of_isAdmissibleComb'] of U0.3.2.1
- ['lineScale'] (Definitions) uses unit theorem ['Data.lineMultiplier_integral_and_small'] of U0.5.3.1.7.1
- ['Lift.KummerChart.PairingSide.SidePairing.scaledCupBounds_of_killsCokernel'] (Library) uses unit theorem ['Lift.KummerChart.PairingSide.SidePairing.scaledCupBounds_of_points_at_cuts'] of U0.5.1.3.2.2.2.2.1
- ['Data.hasRigidLabels_spaceY_zero'] (Library) uses unit theorem ['Data.occurringLabels_subsingleton'] of U0.5.2.2
- ['Data.det_heckeOnGood_eq'] (Library) uses unit theorem ['Data.trace_heckeOnGood_eq'] of U0.5.2.3

### moved_down (3)

A non-theorem piece of a unit (shell or auxiliary) that is also used from the bottom layer or from a unit that does not lie above it; it cannot stay in the unit file, so it was moved to Library/Definitions.

- ['Parameters.intVacuum_finVec_eq_prod']: U0.3.2.1.1 -> Library (used by ['Parameters.norm_intVacuum_le'] in Library)
- ['Data.det_heckeOnGood_eq']: U0.5.2 -> Library (used by ['Data.goodForms_inf_eigenPart_eq_bot'] in Library)
- ['Data.hasRigidLabels_spaceY_zero']: U0.5.2 -> Library (used by ['Data.finrank_rows_eq_finrank_goodForms'] in U0.4.2.1)

### moved_from_unused_for_environment (1)

Declarations not reachable through proof terms or references, but carrying simp/instance attributes in the original environment of a declaration that needs it (data/full_env.tsv): moved from unused/ to the bottom layer.

- ['toAdele_inv_mul_cancel']: unused -> Library (environment of exists_isUnit_sub_star_Ohat)

### moved_down_for_environment (1)

Auxiliary declarations of a unit that carry simp/instance attributes and are part of the original environment of a declaration elsewhere (data/full_env.tsv): moved to the bottom layer so that it can be imported there.

- ['seriesToCp_smul']: unit U0.5.3.2.2.3.1.1 -> Library (environment of CMLattice.multiPhiRing)

### added_for_local_attribute (46)

Pieces between members of such a group (used by a later member, using an earlier one) that had to join it to keep imports acyclic.

- ['instStarRingRingOfIntegers_lib']
- ['tendsto_place_comap_cofinite']
- ['conjLoc']
- ['StablyUnram']
- ['instCompactSpaceSubtypeGeneralLinearGroupMemSubgroupProIwahori']
- ['IsExponent']
- ['torusChar']
- ['isCompact_residuePreimage']
- ['Heisenberg.OrthogonalSum.measurePreserving_equiv']
- ['Heisenberg.OrthogonalSum.integral_eq_integral_prod']
- ['glMultiplier_star_inv_mul']
- ['Sat.glMultiplier_transpose']
- ['QuadField.instUniqueInfinitePlaceSubtypeComplexMemIntermediateFieldRat']
- ['QuadField.instIsQuadraticExtensionRatSubtypeComplexMemIntermediateField']
- ['QuadField.instIsCMFieldSubtypeComplexMemIntermediateFieldRat']
- ['QuadField.sqrtNegDInt']
- ['QuadField.instNumberFieldSubtypeComplexMemIntermediateFieldRat']
- ['QuadField.instNeZeroNat']
- ['QuadField.finrank_K']
- ['thetaBdR']
- ['instIsDomainBPlus']
- ['instIsDomainAmax']
- ['IsAppellHumbert.ne_zero']
- ['instIsPosRiemannHSMulNatRealComplexFormOfNeZero']
- ['Space.dataInner_projOn']
- ['normalisedTorus']
- ['Lagrangian.zeroTerm']
- ['Comparison.IsBijective.trans']
- ['Comparison.IsBijective.precomp_of_bijective']
- ['Comparison.HasUnivPoints.isBijective_of_isPullback']
- ['Comparison.HasUnivPoints.isBijective']
- Lib/Cohomology/Etale/BijectiveComparisons.lean
- ['TotalH.cup']
- ['cup']
- ['TotalH.comp_assoc_of_eq']
- ['semilinearOfBasis']
- ['hodgeCoeff']
- ['HodgeTest.formBasis']
- ['HodgeTest.baseProj']
- ['HodgeH']
- ['HodgeH.map']
- ['HodgeTest.baseComparison']
- ['HodgeH.baseChange']
- ['EtaleChart.exists_isLocalSymbol']
- ['Parameters.expand_pow_cyclotomic']
- Lib/Weil/Construction/WeilOperators.lean

### moved_for_local_attribute (295)

Lean constraint: a declaration with a local attribute (`@[local simp] lemma`, `local instance`, `@[local grind]`, …) or a `private` declaration acts only in its own file and scope, and `attribute [irreducible] x` must be in x's file. Such a declaration and the pieces of its scope that use it (directly, or through simp/grind/fun_prop for bottom-layer pieces) are kept in one file of their own. The group goes to the destination of most of its members; these pieces were moved to that destination (between bottom-layer folders).

- ['v_algebraMap_eq_valuation']: Bookkeeping -> Definitions (with ['v_algebraMap_eq_valuation'], Lib/Adelic/Adeles/CoprimeValuation.lean:118)
- ['DenseRange.eq']: Library -> Definitions (with ['v_algebraMap_eq_valuation'], Lib/Adelic/Adeles/CoprimeValuation.lean:118)
- ['tendsto_place_comap_cofinite']: Library -> Definitions (with ['v_algebraMap_eq_valuation'], Lib/Adelic/Adeles/CoprimeValuation.lean:118)
- ['continuous_adeleMap']: Library -> Definitions (with ['v_algebraMap_eq_valuation'], Lib/Adelic/Adeles/CoprimeValuation.lean:118)
- ['adeleMap_algebraMap']: Library -> Definitions (with ['v_algebraMap_eq_valuation'], Lib/Adelic/Adeles/CoprimeValuation.lean:118)
- ['map_star_complex']: Library -> Definitions (with ['v_algebraMap_eq_valuation'], Lib/Adelic/Adeles/CoprimeValuation.lean:118)
- ['mem_star_place']: Bookkeeping -> Definitions (with ['v_algebraMap_eq_valuation'], Lib/Adelic/Adeles/CoprimeValuation.lean:118)
- ['valuation_star']: Library -> Definitions (with ['v_algebraMap_eq_valuation'], Lib/Adelic/Adeles/CoprimeValuation.lean:118)
- ['twistedNorm_conj']: Library -> Definitions (with ['twistedNorm'], Lib/General/Groups/ValuationPair.lean:348)
- ['twistedNorm_mem']: Library -> Definitions (with ['twistedNorm'], Lib/General/Groups/ValuationPair.lean:348)
- ['atPlace_atSplit']: Bookkeeping -> Definitions (with ['evalAt_star_locGL'], Lib/Adelic/Unitary/SpaceDefs.lean:143)
- ['mem_Kf']: Library -> Definitions (with ['evalAt_star_locGL'], Lib/Adelic/Unitary/SpaceDefs.lean:143)
- ['G.mat_one']: Bookkeeping -> Definitions (with ['evalAt_star_locGL'], Lib/Adelic/Unitary/SpaceDefs.lean:143)
- ['G.mat_mul']: Bookkeeping -> Definitions (with ['evalAt_star_locGL'], Lib/Adelic/Unitary/SpaceDefs.lean:143)
- ['G.continuous_mat']: Bookkeeping -> Definitions (with ['evalAt_star_locGL'], Lib/Adelic/Unitary/SpaceDefs.lean:143)
- ['volume_Kf']: Library -> Definitions (with ['evalAt_star_locGL'], Lib/Adelic/Unitary/SpaceDefs.lean:143)
- ['Space.xFin']: Definitions -> Library (with ['Space.xFin'], Lib/Adelic/Adeles/RationalPoints.lean:184)
- ['stdSpace_embFin']: Bookkeeping -> Library (with ['Space.xFin'], Lib/Adelic/Adeles/RationalPoints.lean:184)
- ['Space.fact_embFin_injective']: Bookkeeping -> Library (with ['Space.xFin'], Lib/Adelic/Adeles/RationalPoints.lean:184)
- ['reduceAt_idem']: Library -> Definitions (with ['idem_apply'], Lib/Adelic/Adeles/AdeleIdempotent.lean:35)
- ['idem_of_notMem']: Bookkeeping -> Definitions (with ['idem_apply'], Lib/Adelic/Adeles/AdeleIdempotent.lean:35)
- ['idem_mul_mem_Ô']: Library -> Definitions (with ['idem_apply'], Lib/Adelic/Adeles/AdeleIdempotent.lean:35)
- ['v_star_apply']: Bookkeeping -> Definitions (with ['idem_apply'], Lib/Adelic/Adeles/AdeleIdempotent.lean:35)
- ['q_star']: Library -> Definitions (with ['idem_apply'], Lib/Adelic/Adeles/AdeleIdempotent.lean:35)
- ['star_idem']: Bookkeeping -> Definitions (with ['idem_apply'], Lib/Adelic/Adeles/AdeleIdempotent.lean:35)
- ['abs_log_norm_eulerProd_le']: Library -> Definitions (with ['eulerProd_eq_exp'], Lib/ClassField/HeckeL/EulerProduct.lean:175)
- ['frequently_prime_q']: Library -> Definitions (with ['eulerProd_eq_exp'], Lib/ClassField/HeckeL/EulerProduct.lean:175)
- ['range_atSplit']: Library -> Bookkeeping (with ['atPlace_atSplit_of_ne'], Lib/Adelic/Adeles/LocalComponents.lean:124)
- ['continuous_atSplit']: Definitions -> Bookkeeping (with ['atPlace_atSplit_of_ne'], Lib/Adelic/Adeles/LocalComponents.lean:124)
- ['atSplits']: Definitions -> Bookkeeping (with ['atPlace_atSplit_of_ne'], Lib/Adelic/Adeles/LocalComponents.lean:124)
- ['atSplits_mem_supportedOn']: Library -> Bookkeeping (with ['atPlace_atSplit_of_ne'], Lib/Adelic/Adeles/LocalComponents.lean:124)
- ['atSplits_mem_Kf']: Library -> Bookkeeping (with ['atPlace_atSplit_of_ne'], Lib/Adelic/Adeles/LocalComponents.lean:124)
- ['IsUnitary.adjoint_eq_inv']: Library -> Definitions (with ['instModuleRat_lib'], Lib/General/Groups/CompactMean.lean:21)
- ['IsUnitary.compactMean_adjoint']: Library -> Definitions (with ['instModuleRat_lib'], Lib/General/Groups/CompactMean.lean:21)
- ['mem_proIwahori_iff_of_unitriangular']: Library -> Definitions (with ['residue_eq_one_iff_lt'], Lib/Adelic/Unitary/CongruenceLevel.lean:195)
- ['transvectionGL_mem_proIwahori']: Library -> Definitions (with ['residue_eq_one_iff_lt'], Lib/Adelic/Unitary/CongruenceLevel.lean:195)
- ['diagGL_mem_intGL']: Library -> Definitions (with ['residue_eq_one_iff_lt'], Lib/Adelic/Unitary/CongruenceLevel.lean:195)
- ['Heisenberg.IsVacuum.continuous']: Library -> Definitions (with ['Heisenberg.IsVacuum.norm_apply_le'], Lib/Weil/Construction/Model.lean:69)
- ['Heisenberg.IsVacuum.valueAt_apply']: Bookkeeping -> Definitions (with ['Heisenberg.IsVacuum.norm_apply_le'], Lib/Weil/Construction/Model.lean:69)
- ['Heisenberg.IsVacuum.vacElem_apply']: Bookkeeping -> Definitions (with ['Heisenberg.IsVacuum.norm_apply_le'], Lib/Weil/Construction/Model.lean:69)
- ['Heisenberg.IsVacuum.heisOp_apply']: Bookkeeping -> Definitions (with ['Heisenberg.IsVacuum.norm_apply_le'], Lib/Weil/Construction/Model.lean:69)
- ['Heisenberg.OrthogonalSum.tmul_vacElem']: Library -> Definitions (with ['Heisenberg.Rep.left'], Lib/Weil/Construction/OrthogonalSum.lean:63)
- ['Heisenberg.OrthogonalSum.heisOp_tmul']: Library -> Definitions (with ['Heisenberg.Rep.left'], Lib/Weil/Construction/OrthogonalSum.lean:63)
- ['principalMinor_eq_det']: Bookkeeping -> Definitions (with ['principalMinor_eq_det'], Lib/General/LinearAlgebra/HuaIntegral.lean:125)
- ['principalMinor_of_forall']: Bookkeeping -> Definitions (with ['principalMinor_eq_det'], Lib/General/LinearAlgebra/HuaIntegral.lean:125)
- ['principalMinor_of_forall_not']: Bookkeeping -> Definitions (with ['principalMinor_eq_det'], Lib/General/LinearAlgebra/HuaIntegral.lean:125)
- ['principalMinor_one']: Bookkeeping -> Definitions (with ['principalMinor_eq_det'], Lib/General/LinearAlgebra/HuaIntegral.lean:125)
- ['norm_det_le_norm_pow']: Library -> Definitions (with ['principalMinor_eq_det'], Lib/General/LinearAlgebra/HuaIntegral.lean:125)
- ['hua_integral_le']: Library -> Definitions (with ['principalMinor_eq_det'], Lib/General/LinearAlgebra/HuaIntegral.lean:125)
- ['piTensor_polyVector']: Library -> Definitions (with ['pi_realMeasure'], Lib/Weil/Fock/FockTensor.lean:157)
- ['realInner_piTensor']: Library -> Definitions (with ['pi_realMeasure'], Lib/Weil/Fock/FockTensor.lean:157)
- ['realWeil_piTensor']: Library -> Definitions (with ['pi_realMeasure'], Lib/Weil/Fock/FockTensor.lean:157)
- ['realBoxProd_polyVector']: Library -> Definitions (with ['pi_realMeasure'], Lib/Weil/Fock/FockTensor.lean:157)
- ['mem_integralBox']: Library -> Definitions (with ['IsSchwartzBruhat'], Lib/Weil/MixedModel/AdelicSum.lean:36)
- ['detOn_apply']: Library -> Definitions (with ['IsSchwartzBruhat'], Lib/Weil/MixedModel/AdelicSum.lean:36)
- ['detOn_eq_prod']: Library -> Definitions (with ['IsSchwartzBruhat'], Lib/Weil/MixedModel/AdelicSum.lean:36)
- ['mul_heisenbergElem']: Library -> Definitions (with ['heisenbergElem_mulVec'], Lib/DiscreteSeries/Bruhat/BigCell.lean:127)
- ['heisenbergElem_mul']: Library -> Definitions (with ['heisenbergElem_mulVec'], Lib/DiscreteSeries/Bruhat/BigCell.lean:127)
- ['unipotentBelow_induction']: Library -> Definitions (with ['heisenbergElem_mulVec'], Lib/DiscreteSeries/Bruhat/BigCell.lean:127)
- ['exists_eq_heisenbergElem_of_mem']: Library -> Definitions (with ['heisenbergElem_mulVec'], Lib/DiscreteSeries/Bruhat/BigCell.lean:127)
- … (235 more in `state/generate.json`)

### colocation_conflict (1)

A piece that had to stay in a unit file with a local-attribute declaration of that unit, although a bottom-layer declaration also uses it; the bottom-layer file imports the unit file (the import graph stays acyclic and the tree builds), which breaks the layering and is reported here.

- ['exists_null_coupling_frames'] was kept in unit U0.3.3.2.1.1 with a local attribute but ['Data.isGeneric_unfoldStage'] (Library) needs it

### private_ok (1)

Private declarations: each is in the same file as all its users.

- private eventually_zpow_mul_mem_range (Lib/Cohomology/ProperBaseChange/KummerLine.lean:26) in Definitions/Lib/Cohomology/ProperBaseChange/KummerLine_2.lean; users: ['exists_noetherian_fg_filtration'] in Definitions/Lib/Cohomology/ProperBaseChange/KummerLine_2.lean

## 4. Build

`lake build` in `$RH_HOME/units-compact-build` (an rsync of the generated tree plus a full copy of the original project's `.lake/packages`; the original project was not touched): exit code 0, 1191 s.

- Lake jobs: 12612; modules of the new tree compiled (.olean present): 3561 of 3561.
- Modules that failed: 0; error messages: 0.
- Lake: **Build completed successfully.**

`#print axioms riemannHypothesis`, new tree against original project:

```
new tree:  'riemannHypothesis' depends on axioms: [propext, Classical.choice, Quot.sound]
original:  'riemannHypothesis' depends on axioms: [propext, Classical.choice, Quot.sound]
```

Rounds of the last `reorg.py all` run (generate → check → build → repair): [{"round": 1, "returncode": 0, "seconds": 1191}]

How the build was reached (all by moving declarations, never by editing them): the dependency rules in section 2; files that are contiguous runs of their original file and import their whole transitive closure in original order (Lean prefers, among instances and simp lemmas of equal priority, the later declared one, so declaration order matters); and the two repair lists filled from build errors — `data/full_env.tsv` (the declaration imports every earlier bottom-layer piece of its original environment; attribute-carrying pieces from unused/ or from other units are moved down for it) and `data/colocate.tsv` (the declaration stays in one file with what it uses from its own original file). Both lists are inputs of the next run, so the tool reproduces this tree deterministically.

