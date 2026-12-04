# Split plan applied (2026-11-29)

Source: `summarytest/SPLIT_PLAN.md` §0 and `summarytest/reclass.jsonl`. Authorised by the user (new child unit for the link-pairing estimate, name for the normalized frame, the added sentences). Later instruction from the user: **no Lean run for the new child**. It is marked passed by inheritance from the parent's verified reconstruction (see 1.4).

**Backups** (taken before any edit) are in `split_apply/backup/`:
- consistent copies of `runs/TR2/store.sqlite` and `runs/TR3/store.sqlite` (sqlite backup API);
- the `state.json`, `paper.md` and `appendix.json` of every unit touched;
- the reader app files, the reader cards and manifest, the long paper and site-v1 outputs, and `site-v1.tar.gz`.

**Reverting:** copy the files back. `split_apply/edits.jsonl` logs every write. State and store writes held `runs/<RUN>/dispatch.lock` (fcntl).

No pipeline was running. `repair_loop.sh` was left running. It acts only on paused, lean_open or active-stage units, and every unit touched here is at `done/passed`.

**Scripts:** `apply_lib.py`, `apply_texts.py`, `apply_split.py` and `sentences.json`. Copies, together with the editor prompt and its output, are committed in rh-repro under `tools/split_apply/`.

"Core idea" below means the plan core idea (`confirmed.plan.core_idea`, same as the store record's `core_idea`). This is the summary the agents used. Each edit was applied in four places:
- `confirmed` in `state.json`;
- `closing.confirmed` in `state.json`;
- the store record in TR2 and TR3, wherever the unit has one;
- `paper.md`, regenerated wherever the paper changed.

## 1. New child unit U0.4.1.1.1.5.4 "The link-pairing estimate" (TR3)

### 1.1 Registration

- **Store** (TR3, which holds the tree):
  - units row `U0.4.1.1.1.5.4`, with parent `U0.4.1.1.1.5` and status `passed`;
  - unit_names row `Filling.exists_link_split_le_classGauge → U0.4.1.1.1.5.4`;
  - edges row from the parent to the child, with the role text;
  - the parent record's `used_units`, `children`, `rows` and `coverage` are updated.
- **State:** `runs/TR3/units/U0.4.1.1.1.5.4/state.json`.
  - `stage=done` and `outcome=passed`, with an `inherited_pass` record.
  - Its skeleton is the target's skeleton, built from the map.
  - Its plan rows are the region of `exists_link_split_le_classGauge` together with the region of `minorNorm_sq_le_linkDiscSq_mul`. `minorNorm_sq_le_linkDiscSq_mul` is a shell; its destinations are taken from the parent's rows.
  - Also written: `paper.md` and `appendix.json`.

### 1.2 Texts

The texts were produced by the Claude Opus editor (`claude -p --model claude-opus-5-5`) and then checked by program.

The moved §3.1–3.3 is **verbatim**. It differs from the original only in:
- renumbering: Lemma 3.1 → 2.1, Prop. 3.2 → 2.2, Prop. 3.3 → 2.3, (3.1) → (2.1), Lemma 2.2 → 1.1;
- two connecting sentences:
  - "The test vectors compare the leading minor with the discriminant of any family of link vectors on which L is injective."
  - "Combining the lifting lemma, the minor bound and a sublattice-index bound, we now prove the main result of this section."

Every other paragraph of the child's §0–§1 is a verbatim copy from the parent. The exceptions are the overview, the section headings and one introductory sentence.

Two later program edits:
- the heading `## The link-pairing estimate` was added;
- in appendix entry A.24, "Lemma 2.2" was changed to "Lemma 1.1", for the renumbering.

Child texts:
- **Statement:** Let γ be a term of level j whose reduction s agrees and satisfies the fixing condition with norm at least x, and let γ′ be any rational element. Then link γ splits as a basis of link γ ∩ link γ′ together with i complementary vectors y, where i is the codimension of the intersection, and k ≤ dim T° + i + (j−ϱ)₊. Moreover the lattice spanned by y admits integral lifts whose squared discriminant, multiplied by (P(γ,γ′)·x′)², is at most G_j(γ)².
- **Precise statement:** Proposition 3.3 of the parent, word for word, with (a), (b) and (c). Before it come the standing hypotheses (an admissible datum over a stably unramified CM field). After it come the definitions of d, P and G. This is the statement the parent's proof uses through Proposition 3.4. It matches the Lean target and `rec_one_order`.
- **Core idea:** Split the link of γ into three Q₁-orthogonal blocks m₀ | u | y: the part of L_∩ killed by the z-pairing, a z-transverse complement u inside L_∩, and a complement y of L_∩. Apply the lifting lemma to the whole basis, and split its discriminant multiplicatively. Two test vectors with Gram determinant N²(1−uū) show that the block u costs at most max(‖𝗀‖_∞, N^fΔ_j)/Δ_j, with an extra factor x at the top level from the fixing condition. The sublattice-index bound gives (disc(L_c∩T°)·o)² ≤ d(m₀,a) for the m₀-block; dividing out leaves (P·x′)²·d(y,v) ≤ G_j(γ)².
- **Proof outline:** Steps 1–4 are the parent's outline Step 3(a)–(d), with sentence S1 inserted (in the child's notation x).
- **Appendix:** the 32 parent entries the child's text needs, renumbered A.1–A.32. The old → new numbering is recorded in `split_apply.appendix_from_parent` in the state. They are also written to `appendix_results` under the child.

### 1.3 Parent U0.4.1.1.1.5

- **Paper:** §3.1–3.3 is replaced by
  - "### 3.1–3.3. Splitting a link against another (the link-pairing estimate)";
  - one connecting sentence: "The test vectors, the minor bound and the splitting of a link against another are proved in the section *The link-pairing estimate*, which yields the following statement used in §3.4.";
  - Proposition 3.3, verbatim, marked "proved in its own section". The label is kept, so §3.4 and §4 still refer to it correctly.
- **Remarks:** "Lemma 3.1 makes" became "the test vectors of the link-pairing estimate make".
- **Appendix entries moved out** (old labels): A.8, 9, 10, 12, 23, 28, 29, 30, 31, 33, 37. No remaining text of the parent uses them. The rest are renumbered A.1–A.27, and every A.n in the paper and appendix is rewritten (old → new: 11→8, 13→9, …, 34→24, 35→25, 36→26, 38→27). The removed entries' `appendix_results` rows for the parent were deleted; they now exist under the child.
- **Core idea:**
  - before: "…The comparison is the link-pairing estimate: the leading minor…"
  - after: "…The comparison is the link-pairing estimate (its splitting of one link against another is proved in its own section): the leading minor…". The phrase is kept as a reference to the child.
- **Plan:**
  - the new child entry is added to `children`;
  - in the rows, `exists_link_split_le_classGauge` and `minorNorm_sq_le_linkDiscSq_mul` change from `shell` to `child_unit` (target `exists_link_split_le_classGauge`);
  - sentence S1 is inserted in outline Step 3(c).
- **Lean:** not redone. The parent passed (`lean-report-2.json`: passed, 0 sorries, 0 errors).
  - Its reconstruction already re-proves the child's material from the prose, as private lemmas: `rec_one_order` (reconstructed.lean:943) for Prop. 2.3, `rec_complement_bound` (:737) for Prop. 2.2, and `rec_two_vectors` / `rec_z_vectors` (:472/:544) for Lemma 2.1.
  - These are used through `rec_pair_invariant` (:1233, Prop. 3.4) in the main proof (:1332).
  - The reconstruction does not cite the original declaration by name. In the original project, `exists_link_split_le_classGauge` is used by the parent theorem (CrudeEnergy.lean:133) and by `pairInvariant_mul_le`.
  - This is recorded in `split_apply` in the parent's state.

### 1.4 Lean result of the new unit

**No separate Lean run was made** (user decision). The new unit is marked **passed by inheritance**, and its state's `inherited_pass` names the reconstructed lemmas that carry each result:

| result | carried by (in the parent's `reconstructed.lean`) |
|---|---|
| Prop. 2.3, target `Filling.exists_link_split_le_classGauge` | `rec_one_order` (:943), together with `rec_common_lattice`, `rec_common_gram`, `rec_common_span`, `rec_common_leftInv`, `rec_gauge_assemble` and `rec_linkDisc_nonneg` |
| Prop. 2.2 (`minorNorm_sq_le_linkDiscSq_mul`) | `rec_complement_bound` (:737), together with `rec_complement_gram`, `rec_lift_minor`, `rec_independent_minor`, `rec_finAdele_det_unit`, `rec_submatrix_product`, `rec_norm_*` and `rec_z_rows_zero` |
| Lemma 2.1 (test vectors) | `rec_swap_link`, `rec_two_vectors`, `rec_z_vectors`, `rec_pair_det_formula`, `rec_coeff_gram`, `rec_top_z_dimension`, and the diagonal lemmas (:433–455) |

## 2. U0.5.2.1.1.1.1.1: Lemma 1 (normalized frame) (TR3)

- **Core idea**, inserted after "are Weil translates of the product datum v ⊠ v₁": " — with the Witt transport taken at a normalized frame z(x), constant on each GL_b-orbit, so one block-diagonal real correction cancels it for all B (Lemma 1, normalized frame) —".
- **Paper, Step 1:** "**Lemma 1.**" became "**Lemma 1** (normalized frame).".
- **Paper, Step 4:** after "Sl_D(Φ; x) = τ(z(x), x) for every x ∈ 𝕄." the following was added: "The slices are thus built at the normalized frame z(x) of Lemma 1 (normalized frame): the Witt transport k(z(x)) depends only on the column space of x, so it is constant on each orbit h⁻¹x₀·GL_b, and one block-diagonal real correction undoes it for all B at once (Step 5)."
- No Lean work.

## 3. The 8 inserted sentences

Where both deciders proposed a fix, the two fixes were merged into one sentence. Placement follows the fixes. Where a fix named a spot in the outline that the outline already covers, the core idea was used, since that is what the agents read (see S6 and S8). No contested item was split or named.

| # | unit / item | placed in | sentence |
|---|---|---|---|
| S1 | U0.4.1.1.1.5 C2 (c) top-level diagonal case | parent proof outline Step 3(c), after "…otherwise the index is ≥ 1."; also the child's outline Step 3, with x in place of X | When j = ϱ+1 and i = 0, Lε is invertible (𝗀 ≠ 0), so dim(link γ ∩ ker L) = k−1 and r = 2, and the pairing determinant δ = det((Lu)b) of the integral lifts with z and κz is at once the full 2×2 determinant to which the fixed-vector index bound applies, so that [δ] ≥ X, and the test-vector determinant in the Liouville inequality of (b), so that inequality may be run with x₀ = X in place of 1 and gives (X·Δ_j(γ))² ≤ d(u)·max(‖𝗀(γ)‖_∞, N^f·Δ_j(γ))². |
| S2 | U0.4.1.1.1 C3 (c) sieve top form J′_n | child statement: the sieve-system child entry `exists_finite_sieveSystem` in the parent's plan (precise statement, appended) | Equivalently, the floor forms J′_j = floorForm_j/μ_Z (j ≤ ϱ) and the top form J′_n = K_V/(vol V·μ_Z) form a sieve system on ∏_{w∈T} E_w with bottom bound e = (1 + b⁻⁶)·b^{−6k\|Σ\|} and the head weights and frequency bound required by the global sieve, so that the right side of each per-t block bound is the J′_n-quadratic form weighted by the band-limit forms ∏_v J_{v,n}, and summing it over t gives exactly the left side of the global sieve. |
| S3 | U0.4.1.1.1 C4 (c) intermediate group Z | proof outline Step 6, after "…and by integrality off T." | In particular, since each lift n_j reduces to s_j ∈ Ω_Σ, the sieve-system result (Theorem B(i)) gives (n_j)_T ∈ Z for the same intermediate group K(g) ⊆ Z ⊆ K that is used in its sieve system (Theorem B(ii)); this is the fixing hypothesis of the block bound, and it is how the vector-fixing condition on s reaches the frequency sieve. |
| S4 | U0.5.1.3 C2 (c) scalar inertia element δ | definition entry `IsRow`: new version 2 (draft, unit U0.5.1.3) in the TR2 and TR3 stores, appended | The inertia element γ of (5) lies in inertia above a level place v \| g₀g₁ with v ∤ ℓ and acts by a scalar y with (y^{ℓ^a})^j − 1 a unit for all a ≥ 0 and 1 ≤ j ≤ 4r+2; when the auxiliary places Q are auxiliary for the bad places, v ∉ Q ∪ Q̄, so cyc(γ) = ψ(γ) = 1, and the pigeonhole lemma then gives a power δ = γ^i that meets the density hypothesis of the triangle theorem on the Frobenius set W. |
| S5 | U0.5.1.3.2 C1 (c) detection set | definition entry `IsPrimeTriangle`: new version 2 (draft, unit U0.5.1.3.2) in the TR2 and TR3 stores, appended | Clause (3) is a detection-and-size clause: there is a finite set s with (\|J\| + \|s\|)·h ≤ c such that every cocycle of O/ℓ^ν(−e) unramified outside the places above ℓ and vanishing on s is zero; Ribet's lemma is fed s′ = s ∪ {τ_{j,±}}, since a cocycle vanishing on the tame generators τ_{j,±} is unramified at the w_j and hence detected by s, and \|s′\| ≤ \|s\| + 2\|J\| is what enters the budget. |
| S6 | U0.5.2.1 C2 (c) P = flip(Q̄) is an involution | core idea, after "…into pairings against descents along the opposite-side edges". Outline Step 6(c) already stated it. | (at the near column by reversing the descent kernel and pairing along R; at the far column n+1 by taking Q = flip(P̄) for the polynomial P of R(i, n+1), which gives back P = flip(Q̄) because the signed conjugate transpose is an involution, pairing along F(i, n+1) with Q and then reversing the Q-lift kernel, so that only the nonzero constant c₁′ is divided by) |
| S7 | U0.4.1.1.1 C1, **contested**: σ-independence of the Gram matrix | core idea, after "…each link block unfolds on the open cell into coset amplitudes." | Open-cell blocks are grouped by their top entry t: by the band limits, the Gram matrix of the normalised correlation vectors is ∏_v J_{v,n}(x_v(p,t), x_v(q,t)), which depends on t but not on the Levi element σ, and the product formula matches its normalisation to the finite head density (ρ_p·𝔥(ω_p) = r·√G_t), so one top-kernel quadratic form bounds each group and supplies the product of local forms used by the global sieve. |
| S8 | U0.5.2.1.1.1.1.1 C2, **contested**: B-independent cutoff ρ(h) | core idea, after "…on every slice with proportionality factor λ(v₁)." Outline Step 4 already defines ρ(h). | The large-side cutoff is the product σ(z(x))·σ(k(z(x))⁻¹x); since z(x) depends only on the column space of x, its first factor gives a single ρ(h) = σ(z(h⁻¹x₀)) for all B (when ρ(h) = 0 both sides of the period identity vanish), and the remaining factor, in the transported coordinates, matches the small-side cutoff. |

The full before/after context of each inserted sentence is in `split_apply/work/diffs.txt`. The definition entries keep version 1; version 2 is the old text followed by the appended sentence.

## 4. Reader page: "Summary used by the agents" box

`reader/app/build_reader.py`:
- New function `agent_core(u)`. It returns the literal plan core idea from the passed run state; if there is none, it returns the TR3 store record's core idea.
- New node fields `core` and `core_zh`.
- New stats `core` and `core_zh`.

`reader/app/reader.js` and `reader.css`:
- A small labelled box at the top of each unit's explanation, shown in the page's current language only.
  - English mode: "Summary used by the agents" with the original text.
  - Chinese mode: "Agent 使用的总结（译文）" with the Chinese translation, labelled as a translation.
- The Chinese box falls back to English with the English label when no translation exists.

`reader/app/core_zh.py` (new):
- Opus translates the core ideas in batches of 15.
- A second fresh Opus call checks each batch once. It returned "ok" or a corrected translation.
- The cache is `core_zh.json`, keyed by the sha256 of the English text. It covers all 113 units; the check corrected 6 translations.

## 5. Regenerated outputs

- **Reader cards** (`build_cards.py` → `--interp-pass --force` → `--enforce`, rules v2):
  - U0.4.1.1.1.5 (paper changed);
  - U0.4.1.1.1.5.4 (new; rebuilt after the two later text fixes);
  - U0.5.2.1.1.1.1.1 (paper changed).
  - Also rebuilt because they were already stale before this change (their Lean passes came after the last card build): U0.5.1.3.2.1, U0.5.2 and U0.5.2.1.1.1.1.1.1.
  - All cards are final_pass=True after the interpretation pass. Nothing was left to enforce.
- **Long paper** (`assemble_final.py`): 113 units.
  - The new unit is §4.1.1.1.3.4, "The link-pairing estimate", Proposition 4.1.1.1.3.4.
  - The parent's "Proposition 3.3" now links to it.
  - Unresolved references: 8, the same as before.
- **Reader page and site:** `build_site.py`, using the method page from rh-notes at 8ff96be; `site-v1.tar.gz` repacked.

The new unit has a card but no explainer prose or question yet. The reader shows the card with the usual "explainer not written yet" note.

## 6. Follow-up: core idea of U0.4.1.1.1.5.4 shortened to two sentences

Rule: at most two sentences, saying why the result holds. Rewritten by Opus from the child's section (prompt: `work/prompt_core.md`), consistent with the parent's reference to "the link-pairing estimate". Applied to the plan and editor copies in `state.json` (confirmed and closing) and to the TR3 store record (`core_idea`, `author.core_idea`). After the change: reader card rebuilt (rules v2), Chinese translation added to `core_zh.json` (checked once), reader page and site rebuilt, `site-v1.tar.gz` repacked.

- **Before:** Split the link of γ into three Q₁-orthogonal blocks m₀ | u | y: the part of L_∩ killed by the z-pairing, a z-transverse complement u inside L_∩, and a complement y of L_∩. Apply the lifting lemma to the whole basis, and split its discriminant multiplicatively. Two test vectors with Gram determinant N²(1−uū) show that the block u costs at most max(‖𝗀‖_∞, N^fΔ_j)/Δ_j, with an extra factor x at the top level from the fixing condition. The sublattice-index bound gives (disc(L_c∩T°)·o)² ≤ d(m₀,a) for the m₀-block; dividing out leaves (P·x′)²·d(y,v) ≤ G_j(γ)².
- **After:** Split the link of γ into Q₁-orthogonal blocks m₀ | u | y (the part of the common link killed by the z-pairing, a z-transverse complement u inside the common link, and a complement y of the common link), so that the lifting lemma's bound on the squared discriminant of the whole basis, (Δ_j/(i_j(κ)i_j(κ⁻¹)𝔡(κ)))², factors multiplicatively over the three blocks. Pairing u against the two test vectors, whose Gram determinant N²(1−uū) matches the term discriminant, shows that this block costs at most a factor max(‖𝗀‖_∞, N^fΔ_j)/Δ_j, with an extra factor x at the top level from the fixing condition; the sublattice-index bound gives (disc(L_c∩T°)·o)² ≤ d(m₀,a), and dividing out both blocks leaves (P·x′)²·d(y,v) ≤ G_j(γ)².
