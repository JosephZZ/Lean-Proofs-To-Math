You are the editor of a mathematical exposition organised into sections ("units"). One section (the PARENT, JSON below) proves the coherent-pair bound. Its §3.1–3.3 ("Test vectors", "The minor bound", "Splitting a link against another") are being moved into a NEW CHILD SECTION titled "The link-pairing estimate", which proves Proposition 3.3 (splitting a link against another). §3.4 (the pair inequality) and everything else stay in the parent.

Hard rule: the mathematical content of §3.1–3.3 moves UNCHANGED. Copy the lemma/proposition statements and proofs verbatim (character for character), including their appendix labels "A.n" exactly as they appear in the parent (do NOT renumber A.n labels; they will be renumbered mechanically afterwards). You may only (i) add short connecting sentences, (ii) renumber the section's own results (e.g. Lemma 3.1 -> Lemma 1.1 or similar) consistently, (iii) copy, verbatim, the notation items of the parent's §0 and the lemma(s) of §2 that §3.1–3.3 actually use, so the child section is self-contained, and (iv) state the lifting lemma (Theorem C of the parent's §0.7) verbatim as a cited result. Use mathematical language only: no Lean names, no code identifiers, no talk about units, agents, files or pipelines.

Return ONE JSON object (no prose around it, no code fence) with these keys:
- "statement": one or two sentences, the informal statement of the child's main result (Proposition 3.3 of the parent), consistent with its precise statement.
- "precise_statement": the full precise statement of the main result, self-contained (declare the objects and hypotheses: admissible datum, γ a term over (c,s,c′) of level j with position κ, s agrees and satisfies the fixing condition with norm at least x, γ′ arbitrary, Λ, Λ′, L_∩, T°, i; conclusions (a), (b), (c) exactly as in Proposition 3.3).
- "core_idea": one to two sentences: the mechanism (three-block split m₀ | u | y of the link, lifting lemma, the test-vector minor bound for the z-transverse block u with Gram determinant N²(1−uū) costing max(‖𝗀‖_∞, N^fΔ_j)/Δ_j, and the sublattice-index bound for the m₀-block).
- "paper": the child section in Markdown: a short overview paragraph (connecting text), "## 0. Notation and conventions" with the copied notation items (verbatim), "## 1. ..." etc. with Lemma 2.2 (verbatim, renumbered), then §3.1–3.3 verbatim (renumbered). End the main result's proof with ∎ as in the original. Keep the parent's A.n labels as they are.
- "proof_outline": a proof outline for the child, built from the parent's proof outline Step 3 (a)–(d) (copy wording where possible; renumber as Steps 1–4).
- "key_formulas": list of 2–4 key displayed formulas copied from the moved text.
- "correspondence": the subset of the parent's correspondence list relevant to the child (copy the entries verbatim, keeping "lean" fields unchanged, updating the "human" labels to the child's numbering), with the main result first: {"human": "<label of main result>", "lean": "Filling.exists_link_split_le_classGauge"}.
- "parent_replacement": Markdown text that replaces the parent's three subsections §3.1, §3.2, §3.3 (i.e. everything from the heading "### 3.1. Test vectors" up to, not including, "### 3.4. The pair inequality"). It must cite the child result: a heading "### 3.1–3.3. Splitting a link against another (the link-pairing estimate)" then one connecting sentence saying that the test vectors, the minor bound and the splitting are proved in the section "The link-pairing estimate", followed by the statement of Proposition 3.3 copied verbatim from the parent (keep the label "Proposition 3.3" so that later references in the parent remain valid), marked as proved in its own section.
- "parent_remark_fix": the parent's closing "**Remarks.**" paragraph mentions "Lemma 3.1"; give the replacement text of that paragraph with only the reference adjusted (e.g. "the test vectors of the link-pairing estimate"), everything else verbatim.

PARENT:
{
 "statement": "For a stable set of terms that all have one level j, the energy of the cut amplitude sums exceeds the link energy of any chosen set of links by at most C/(b³⁰·4^{ϱ+1−j}).",
 "precise_statement": "Let the filling datum be admissible over a stably unramified CM field E (one containing a primitive 5040-th root of unity). Let j ∈ {0, …, ϱ+1}. Let T be a stable set of rational elements, all of level j. Let X ≥ 1 be an integer and Ω ⊆ 𝖦 a set of elements that all satisfy the fixing condition with norm at least X. Let R be a set of subspaces of W ⊕ W, and let w ≥ 0 and C be real numbers such that:\n(i) C ≥ 𝖽₁;\n(ii) C ≥ τ²⁰·𝖽₁ if some γ ∈ T that is a term over some (c, s, c′) with s ∈ Ω is in normal form from index 0;\n(iii) C ≥ τ¹²·𝖽/X^k if j = ϱ+1 and some subspace of W ⊕ W does not belong to R.\nSuppose the link energy satisfies Σ_{c,c′} Σ_{s∈Ω} Σ_{Λ∈R} ‖A_{T,Λ}(c,s,c′)‖² ≤ w·ν². Then\nν⁻²·Σ_{c,c′} Σ_{s∈Ω} ‖A_T(c,s,c′)‖² ≤ w + C/(b³⁰·4^{ϱ+1−j}).\nHere 𝖽 is the main energy, 𝖽₁ the Bessel energy, τ = b^{kf/4} the tail scale, ν the unipotent covolume, k = dim X₀, f the number of infinite places of E, A_T(c,s,c′) the cut amplitude sum of the terms of T over (c,s,c′), A_{T,Λ} the same sum restricted to the terms with link Λ, and ‖·‖ the Hilbert–Schmidt norm.",
 "core_idea": "Group the terms by link and expand the square. The diagonal pairs with link in R are the link energy. Every other pair is bounded, via the class-size bound, by a product of class sizes of two congruent near representatives γ, γ′. The link-pairing estimate P(γ,γ′)·P(γ′,γ)·x′² ≤ (2/g)^{2if}·G_j(γ)·G_j(γ′) turns that product into (C/τ³) times pair weights, and the pair weights total at most 2τ². The estimate combines three inputs: the lifting lemma, an exact test-vector identity showing that the leading minor complements the term discriminant (with the factor X coming from the vectors fixed by s), and a Liouville inequality for the link-form pairing of two links, which is integral after division by g.",
 "paper": "**Overview.** We fix an admissible filling datum over a stably unramified CM field E. For a stable set T of rational elements that all have one level j, Theorem 1 compares the energy of the cut amplitude sums with the energy carried by a chosen set R of links. The excess is at most C/(b³⁰·4^{ϱ+1−j}).\n\nThe proof groups the terms of T by their links and expands the square of each amplitude sum. The diagonal pairs whose link lies in R make up exactly the link energy. Every other pair of links is bounded through the class-size bound (Theorem A) by products cs_j(G_j(γ))·cs_j(G_j(γ′)) of class sizes of class gauges of two congruent near class representatives γ, γ′.\n\nThe depth of the section is the link-pairing estimate (Proposition 3.4). If link γ ∩ link γ′ has codimension i in the links, then P(γ,γ′)·P(γ′,γ)·x′² ≤ (2/g)^{2if}·G_j(γ)·G_j(γ′). Here the pair invariants P combine the discriminant of the common link with two indices, and x′ = X when j = ϱ+1 and i = 0. Three ingredients enter.\n(1) The lifting lemma (Theorem C) bounds the discriminant of an integral lattice in the link by the leading minor Δ_j(γ).\n(2) Two explicit test vectors in the link give an exact identity. It shows that the part of the link transverse to X₀ × X₀ costs at most max(‖𝗀(γ)‖_∞, N^f·Δ_j(γ))/Δ_j(γ): the leading minor complements the term discriminant. The vectors fixed by s modulo chosen primes contribute an additional factor X (Lemma A.38).\n(3) A Liouville inequality applies to the link-form pairing of the parts of two links transverse to their intersection. This pairing is integral after division by g, because γγ′⁻¹ lies in the principal level subgroup.\nComparing with the pair weights and summing them with Theorem B (total at most 2τ²) leaves 4C/τ. The surplus power of τ then gives the saving b⁻³⁰·4^{−(ϱ+1−j)}.\n\n## 0. Notation and conventions\n\n**0.1. Fields and indices.**\n- E is a CM field containing a primitive 5040-th root of unity, and f is the number of its infinite places, so [E:ℚ] = 2f. For each infinite place v we fix a complex embedding σ_v and put |a|_v = |σ_v(a)| and ‖a‖_∞ = ∏_v |a|_v.\n- Bars denote complex conjugation of E. Every embedding commutes with it (A.2), and |N_{E/ℚ}(a)| = ∏_v |a|_v² (A.1).\n- O is the ring of integers of E, Ô its profinite completion, and 𝔸_f the finite adeles.\n- For a ∈ 𝔸_f^×, the generalised index [a] = [Ô : aÔ] is the factor by which multiplication by a⁻¹ scales Haar measure. It is multiplicative and satisfies [ā] = [a]. It is a positive integer when a is integral (A.4), and [n] = n^{2f} for a positive integer n (A.3).\n- We extend [·] by 0 to non-invertible finite adeles. Every determinant to which a lower bound on [·] is applied below is first shown to be invertible.\n- Matrices over E are regarded as finite adelic matrices through the diagonal embedding.\n\n**Lemma 0.1.** For a ∈ E^×, [a] = |N_{E/ℚ}(a)|.\n\n*Proof.* By definition [a] = ∏_p |a|_p^{−1}, the product over the finite places with normalised absolute values. The product formula gives ∏_p |a|_p · ∏_v |a|_v² = 1. Hence [a] = ∏_v |a|_v² = |N_{E/ℚ}(a)| by A.1. ∎\n\n**0.2. The space and the link.** V is the hermitian space of the datum. Its form h is conjugate-linear in the first variable, and V = X ⊕ W ⊕ X* with X = ⟨e₁,…,e_ϱ⟩, X* = ⟨e*₁,…,e*_ϱ⟩ and W = X₀ ⊕ Ez, where dim X₀ = k. The form satisfies:\n- X and X* are isotropic and orthogonal to W, and h(e_a, e*_b) = δ_{ab};\n- z ⊥ X₀ and h(z,z) = −N;\n- the restriction h₀ of h to X₀ is positive definite at every infinite place.\n\nFor a matrix p with columns in X₀ we write Gram(p) = (h₀(p_α, p_β)). The frame is f = (f₁,…,f_{ϱ+1}) = (e₁,…,e_ϱ,z). For q ∈ V, [q] denotes its W-component. G is the unitary group of (V,h); its rational points are called rational elements.\n\nFor γ ∈ G(E) put Y_γ = (X + γX)^⊥ and ℓ_γ(y) = ([y],[γ⁻¹y]). The **link** of γ is link γ = ℓ_γ(Y_γ) ⊂ W ⊕ W. On W ⊕ W we use three forms:\n- the link form F(p,q) = h(p₁,q₁) − h(p₂,q₂);\n- the z-pairing L(p) = (h(z,p₁), h(z,p₂)) ∈ E²;\n- the link metric Q₁(p,q) = ½(h(p₁,q₁) + h(p₂,q₂)) + N⁻¹·⟨L(p), L(q)⟩, where ⟨·,·⟩ is the standard hermitian product on E².\n\nExplicitly, for p = (x₁+α₁z, x₂+α₂z) and q = (x′₁+α′₁z, x′₂+α′₂z) with x's in X₀, we have L(p) = −N(α₁,α₂), so ker L = X₀ × X₀, and\n  F(p,q) = h₀(x₁,x′₁) − N·ᾱ₁α′₁ − h₀(x₂,x′₂) + N·ᾱ₂α′₂,\n  Q₁(p,q) = ½h₀(x₁,x′₁) + ½h₀(x₂,x′₂) + (N/2)(ᾱ₁α′₁ + ᾱ₂α′₂).\nPut Θ(x₁+α₁z, x₂+α₂z) = (2x₁ − 2α₁z, −2x₂ + 2α₂z). The formulas give\n  Q₁(p, Θq) = F(p,q),  F(Θp, q) = 4·Q₁(p,q),  hence Q₁(Θp, Θq) = 4·Q₁(p,q).   (0.1)\nFor matrices v, u with columns in W ⊕ W we write v*Q₁u and v*Fu for the matrices of pairings.\n\nBasic facts about links (proved in the appendix):\n- link γ is F-isotropic (A.24) and has dimension k+1 (A.25);\n- link γ is its own F-orthogonal (A.26);\n- Q₁ is positive definite at every infinite place (A.27).\n\n**Squared link discriminant.** For a matrix v over E of link vectors with t columns and e ∈ GL_t(𝔸_f), put\n  d(v,e) = |N_{E/ℚ} det(v*Q₁v)|·[det e]².\nThis is the squared discriminant of the Ô-lattice with adelic basis ve. Indeed, the Gram determinant of ve is det(e*·v*Q₁v·e) = det(v*Q₁v)·(conjugate of det e)·det e. Since [·] is multiplicative and invariant under conjugation, [det Gram(ve)] = [det(v*Q₁v)]·[det e]², which equals d(v,e) by Lemma 0.1. In particular a change of basis e contributes exactly [det e]².\n\n**0.3. Classes, positions, terms.** For a class c let h_c be its representative, B₀ the adapted basis of Λ₀, and C_c = (h_cB₀)⁻¹ the class coordinates. In these coordinates the form has Gram matrix J_lat = B₀*JB₀, the split Gram matrix of the lattice middle Gram matrix T_lat; T_lat is unimodular (A.20). We write h_lat for the form with Gram matrix J_lat. The class coordinates satisfy:\n- C_c fixes e_a, z and e*_a;\n- C_c carries J to J_lat (A.21);\n- on X₀, C_c acts through the class coordinates H_c, an isometry of (X₀, h₀) onto the X₀-part L_c of the lattice of c (A.22).\n\nFor a vector q in lattice coordinates, q_X, q_mid and q_{X*} denote its coordinates on the e_a, on the lattice basis of the middle space X₀ ⊕ Ez, and on the e*_a.\n\nThe position of γ for (c,c′) is κ = C_cγC_{c′}⁻¹. It preserves J_lat and satisfies κe_a = C_cγe_a and κz = C_cγz. The element γ is a term over (c,s,c′) if κ is an integral element of the lattice stabiliser with reduction s ∈ 𝖦; κ then has integral entries (A.7). Terms compose and invert (A.17, A.18). By A.19, an integral κ₀ in the lattice stabiliser with trivial reduction satisfies κ₀ − 1 ∈ g·M(Ô).\n\nAn adelic matrix m with columns in W ⊕ W has **integral lifts at c for γ** if m = ℓ_γ(t)·w, where t is a matrix over E with columns in Y_γ, w is an adelic matrix, and C_c·t·w is integral. If m has integral lifts, so does mU for every integral matrix U.\n\n**0.4. Frame products and level.** Let Z(γ) = (h(f_a, γf_b))_{a,b} be the matrix of frame products and D_l = D_l(γ) its l-th leading principal minor, with D₀ = 1. Put Δ_j(γ) = |N_{E/ℚ} D_j(γ)|/N^{2f(j−ϱ)₊}, where (j−ϱ)₊ = max(j−ϱ, 0). The term discriminant is 𝗀(γ) = D_{ϱ+1}D̄_{ϱ+1} − N²·D_ϱD̄_ϱ.\n\nγ has **level** j ∈ {0,…,ϱ+1} if:\n(1) γ is in normal form from index j: there is c with |c| = 1 such that for every frame index a ≥ j (indices counted from 0, so z has index ϱ) there are coefficient vectors x, y supported on indices ≤ a with Σ_b x_b f_b = Σ_b y_b γf_b, x_a = c and y_a = 1;\n(2) D_j(γ) ≠ 0;\n(3) 𝗀(γ) ≠ 0 exactly when j = ϱ+1.\nSince every embedding commutes with conjugation, |c| = 1 gives cc̄ = 1.\n\n**0.5. Indices, gauges, weights.** For a position κ we use:\n- the row index i_j(κ): the index of the Ô-span of the conjugated first min(j,ϱ) rows of the frame Gram matrix of κ in the span of its conjugated first ϱ rows;\n- the saturation index 𝔡(κ): the index of the Ô-span of the e_a and κe_a in the integral vectors of their span;\n- for a subspace V ⊂ X₀, the frame-value index o(c,κ,V) = [M : M ∩ M′]. Here M is the Ô-module of vectors (h_lat(κf_l, H_cy))_l, where y runs over the integral vectors of V ⊗ 𝔸_f for H_c. These form the Ô-lattice with the sublattice basis m_V. M′ is the Ô-span of the vectors (h_lat(κf_l, e_a))_l for a ≤ ϱ;\n- disc(L_c ∩ V) = [det Gram(m_V)]^{1/2}.\n\nThe **class gauge** of a term γ over (c,s,c′) with position κ is\n  G_j(γ) = max(‖𝗀(γ)‖_∞, N^f·Δ_j(γ)) / (i_j(κ)·i_j(κ⁻¹)).\nThe **common link** T°(γ,γ′) ⊂ X₀ is the set of x for which some (x,x′) lies in link γ ∩ link γ′ ∩ ker L; it is symmetric in γ, γ′. The **pair invariant** is P(γ,γ′) = disc(L_c ∩ T°)·o(c,κ,T°)·𝔡(κ), where κ is the position of γ.\n\nFurther notation:\n- τ = b^{kf/4} is the tail scale, 𝖽 the main energy, 𝖽₁ the Bessel energy, ν > 0 the unipotent covolume;\n- M_i = M₀(2τ²)^i are the count weights, with M₀ = |S̄|·#𝒞·N^{−kf} > 0;\n- κ_cod = (b/g)^{kf}·2τ² is the codimension factor, and m_j = min(j,ϱ);\n- the class size is cs_j(x) = τ²·(D_j/(M₀·g^{2m_j kf}·x^{k+1}))^{1/2}, with D_j = 𝖽 if j = ϱ+1 and D_j = τ^{13−32j}·𝖽₁ if j ≤ ϱ.\n\nTwo elements are congruent terms for (c,c′) if both are terms over (c,s,c′) for the same s. The **pair weight** W_j(γ,γ′) is 0 unless γ, γ′ are congruent terms and both are near class representatives of level j. In that case, with T° = T°(γ,γ′), i° = k − dim T° and positions κ, κ′,\n  W_j(γ,γ′) = M_{i°}⁻¹ · disc(L_c∩T°)^{−(k+1)} · ([Ô^{m_j} : gÔ^{m_j}]·o(c,κ,T°))^{−k} · 𝔡(κ′)^{−k}.\n\n**0.6. Amplitudes and energies.** A_T(c,s,c′) is the cut amplitude sum (a ℬ×ℬ matrix) of the terms of T over (c,s,c′), ‖·‖ is the Hilbert–Schmidt norm, and A_{T,Λ} = A_{T∩link⁻¹(Λ)}. The energy over Ω is ν⁻²·Σ_{c,c′} Σ_{s∈Ω} ‖A_T(c,s,c′)‖². The link energy over Ω and R is Σ_{c,c′} Σ_{s∈Ω} Σ_{Λ∈R} ‖A_{T,Λ}(c,s,c′)‖².\n\nT is stable if, for all rational points u, u′ of the Bessel unipotent group 𝖴, u⁻¹γu′ ∈ T if and only if γ ∈ T. Every element of 𝖴 preserves X and induces the identity on X^⊥/X.\n\n**0.7. Results used.**\n\n**Theorem A** (class-size bound; proved in its own section). Let T be stable with all elements of level j. If s does not agree, then A_T(c,s,c′) = 0. If s agrees, then\n  ‖A_T(c,s,c′)‖ ≤ Σ_γ ν·cs_j(G_j(γ)),\nwhere the sum runs over the γ ∈ T that are terms over (c,s,c′) and near class representatives for (c,c′).\n\n**Theorem B** (total pair weight; proved in its own section). For each level j, Σ_{c,c′} Σ_{γ,γ′} W_j(γ,γ′) ≤ 2τ².\n\n**Theorem C** (lifting lemma; A.34). Let γ be a term over (c,s,c′) of level j with position κ, and put w₀ = i_j(κ)·i_j(κ⁻¹)·𝔡(κ). Then w₀ ≠ 0. Moreover, for every matrix v whose columns form a basis of link γ, there is e ∈ GL(𝔸_f) such that ve has integral lifts at c for γ and d(v,e)·w₀² ≤ Δ_j(γ)².\n\n## 1. The theorem\n\n**Theorem 1.** Let the datum be admissible over a stably unramified CM field E. Let j ∈ {0,…,ϱ+1}, let T be a stable set of rational elements all of level j, and let X ≥ 1 be an integer. Let Ω ⊆ 𝖦 be a set all of whose elements satisfy the fixing condition with norm at least X. Let R be a set of subspaces of W ⊕ W, and let w ≥ 0 and C be real numbers such that:\n(i) C ≥ 𝖽₁;\n(ii) C ≥ τ²⁰𝖽₁ if some γ ∈ T that is a term over some (c,s,c′) with s ∈ Ω is in normal form from index 0;\n(iii) C ≥ τ¹²𝖽/X^k if j = ϱ+1 and some subspace of W ⊕ W does not belong to R.\nIf the link energy of T over Ω and R is at most wν², then the energy of T over Ω is at most w + C/(b³⁰·4^{ϱ+1−j}).\n\n*Remarks.* The hypothesis w ≥ 0 is stated explicitly. It is automatic when the link-energy hypothesis is read as an inequality of real numbers, since the link energy is nonnegative. It is genuinely needed if the right-hand side is read as max(wν², 0): with Ω = ∅ and w < 0 the conclusion would fail. Condition (ii) is required only for terms over (c,s,c′) with s ∈ Ω; the proof uses it exactly in that form.\n\n## 2. Two elementary lemmas\n\n**Lemma 2.1.** For u, u′ ∈ 𝖴(E) and γ ∈ G(E), link(u⁻¹γu′) = link γ. Consequently, for every stable T and every subspace Λ, the set T ∩ link⁻¹(Λ) is stable.\n\n*Proof.* Since u′ preserves X, u⁻¹γu′X = u⁻¹γX. Hence y ⊥ X and y ⊥ u⁻¹γu′X if and only if ŷ := uy satisfies ŷ ⊥ uX = X and ŷ ⊥ γX.\n\nFor such ŷ, the vector y = u⁻¹ŷ lies in X^⊥, and u⁻¹ induces the identity on X^⊥/X, so [y] = [ŷ].\n\nFurther, (u⁻¹γu′)⁻¹y = u′⁻¹γ⁻¹ŷ. Here γ⁻¹ŷ ∈ X^⊥ because ŷ ⊥ γX, so [u′⁻¹γ⁻¹ŷ] = [γ⁻¹ŷ].\n\nThus ℓ_{u⁻¹γu′}(y) = ℓ_γ(ŷ), and the two links coincide. The second statement follows because T is stable and the link is invariant. ∎\n\n**Lemma 2.2.** For any κ ∈ G and any vector q, (h(z,q), h(κz,q)) = L(ℓ_κ(q)) with ℓ_κ(q) = ([q],[κ⁻¹q]). The same identity holds for h_lat in lattice coordinates.\n\n*Proof.* z is orthogonal to X and X*, so h(z,q) = h(z,[q]). Also h(κz,q) = h(z,κ⁻¹q) = h(z,[κ⁻¹q]). For h_lat, use that C_c fixes z, e_a, e*_a and is an isometry. ∎\n\n## 3. The link-pairing estimate\n\n### 3.1. Test vectors\n\n**Lemma 3.1.** Let γ have level j.\n\n(a) There are a₁, a₂ ∈ X₀ and u ∈ E with 𝗀(γ) = D_j·D̄_j·(1 − uū) such that ε₁ = (a₁ − z, uz) and ε₂ = (ūz, a₂ − z) lie in link γ. For every q ∈ link γ, Q₁(ε_i, q) = L(q)_i for i = 1, 2. In particular, for ε = (ε₁ ε₂),\n  ε*Q₁ε = Lε = N·(1, −ū; −u, 1),  det(Lε) = N²(1 − uū).\n\n(b) If j ≤ ϱ, then L(link γ) has dimension at most 1.\n\n*Proof.* (a) By A.33 there are a₁ and u with ε₁ ∈ link γ and 𝗀(γ) = D_jD̄_j(1 − uū). By A.31, γ⁻¹ has level j, so A.33 gives (a₂ − z, u₂z) ∈ link γ⁻¹ for some a₂, u₂. Substituting y = γ⁻¹y′ shows link γ⁻¹ = {([γ⁻¹y′],[y′])}, the swap of link γ. Hence (u₂z, a₂ − z) ∈ link γ.\n\nNow let q = (x′₁+α′₁z, x′₂+α′₂z) ∈ link γ. Isotropy (A.24) gives F(ε₁,q) = h₀(a₁,x′₁) + Nα′₁ + Nūα′₂ = 0. Therefore\n  Q₁(ε₁,q) = ½h₀(a₁,x′₁) − (N/2)α′₁ + (N/2)ūα′₂ = −Nα′₁ = L(q)₁.\nLikewise F((u₂z, a₂−z), q) = −Nū₂α′₁ − h₀(a₂,x′₂) − Nα′₂ = 0. Therefore Q₁((u₂z, a₂−z), q) = −Nα′₂ = L(q)₂.\n\nIsotropy also gives F(ε₁, (u₂z, a₂−z)) = Nu₂ − Nū = 0, so u₂ = ū. Finally Lε₁ = (N, −Nu) and Lε₂ = (−Nū, N).\n\n(b) Normal form at the index ϱ of z gives c ≠ 0 and coefficients with c·z + Σ_{b<ϱ} x_b e_b = γz + Σ_{b<ϱ} y_b γe_b. For y ∈ Y_γ = (X + γX)^⊥, pairing with y gives c̄·h(z,y) = h(γz,y). By Lemma 2.2, L(ℓ_γ(y)) = (h(z,y), h(γz,y)), and the second coordinate equals c̄ times the first. So L(link γ) lies in a line. ∎\n\n### 3.2. The minor bound\n\n**Proposition 3.2.** Let γ be a term over (c,s,c′) of level j with position κ. Assume s agrees and satisfies the fixing condition with norm at least x, where x ≥ 0 is an integer. Let y be a matrix over E with r columns in link γ such that Ly has rank r. Let v ∈ GL_r(𝔸_f), and let w have integral lifts at c for γ with Lw = (Ly)v. Then:\n(i) r ≤ 1 + (j−ϱ)₊;\n(ii) Δ_j(γ)² ≤ d(y,v)·max(‖𝗀(γ)‖_∞, N^fΔ_j(γ))²;\n(iii) if j = ϱ+1 and dim(link γ ∩ ker L) + r = k+1, then x²·Δ_j(γ)² ≤ d(y,v)·max(‖𝗀(γ)‖_∞, N^fΔ_j(γ))².\n\n*Proof.* Write Δ = Δ_j(γ) and μ = max(‖𝗀(γ)‖_∞, N^fΔ).\n\n(a) *An integral unit determinant.* By A.29 (with Lemma 2.2) there is an integral matrix n in lattice coordinates with:\n- h_lat(e_a, n) = h_lat(κe_a, n) = 0 for a ≤ ϱ;\n- (h_lat(z,n), h_lat(κz,n)) = Lw = (Ly)v.\nLet P be the matrix of products h_lat(f_a, n_β) and h_lat(κf_a, n_β); that is, P = (f | κf)*·J_lat·n. Its entries are integral because κ is integral (A.7), J_lat is integral (A.20), and n is integral (A.5). Its rows at the e_a and κe_a vanish, and its rows at z and κz form (Ly)v.\n\nSince the 2×r matrix Ly has rank r, A.8 gives an injective choice ρ of r of its two rows with det((Ly)_ρ) ≠ 0. Let δ be the determinant of the corresponding r×r block of P. Then δ = det((Ly)_ρ)·det v, and δ is integral (A.6).\n\nδ is also invertible. The rational number det((Ly)_ρ) is a nonzero element of E, so its image in 𝔸_f is a unit, with inverse the image of its reciprocal. Multiplying by det v, the determinant of an invertible adelic matrix, preserves this. Hence [δ] ≥ 1 by A.4.\n\n(b) *Comparison with the test vectors.* Take ε from Lemma 3.1, matching row 1 of L (the z-row) with ε₁ and row 2 (the κz-row) with ε₂. Let ε_ρ consist of the ε_i with i in ρ. By Lemma 3.1, (Ly)_ρ = ε_ρ*Q₁y.\n\n(c) *Liouville.* Apply A.36 with Q = Q₁ (positive definite by A.27), a = ε_ρ, b = y, the left factor 1 and the right factor v. Here det(a*Q₁b) = det((Ly)_ρ) ≠ 0. It gives, for every 0 ≤ x₀ ≤ [δ],\n  x₀² ≤ |N_{E/ℚ} det(ε_ρ*Q₁ε_ρ)|·d(y,v).   (3.1)\n\n(d) *The test-vector factor.* By Lemma 3.1, ε_ρ*Q₁ε_ρ is the ρ×ρ block of N·(1, −ū; −u, 1). We distinguish r.\n- r = 0: the determinant is 1, and Δ² ≤ (N^fΔ)² since N ≥ 1 (A.12).\n- r = 1: the block is (N), and |N_{E/ℚ}(N)|·Δ² = N^{2f}Δ² = (N^fΔ)².\n- r = 2: then L(link γ) = E², so j = ϱ+1 by Lemma 3.1(b). Hence Δ = |N D_{ϱ+1}|/N^{2f}, and the block is the whole matrix, with determinant N²(1 − uū). Using A.1 and 𝗀 = D_{ϱ+1}D̄_{ϱ+1}(1 − uū),\n  |N_{E/ℚ}(N²(1−uū))|·Δ² = N^{4f}·|N(1−uū)|·|N D_{ϱ+1}|²/N^{4f} = |N_{E/ℚ}(𝗀(γ))| = ‖𝗀(γ)‖_∞².\nIn every case |N_{E/ℚ} det(ε_ρ*Q₁ε_ρ)|·Δ² ≤ μ².\n\nThe case analysis also proves (i). If r ≤ 1 there is nothing to show, and if r = 2 we found j = ϱ+1, so 2 = 1 + (j−ϱ)₊.\n\n(e) *Proof of (ii).* Take x₀ = 1 ≤ [δ] in (3.1) and multiply by Δ²:\n  Δ² ≤ d(y,v)·(|N det(ε_ρ*Q₁ε_ρ)|·Δ²) ≤ d(y,v)·μ².\n\n(f) *Proof of (iii).* Let j = ϱ+1. By level condition (3), 𝗀(γ) ≠ 0, so 1 − uū ≠ 0 and Lε is invertible. A.10, applied with A = L and the columns of ε in link γ, gives dim(link γ ∩ ker L) = (k+1) − 2. The hypothesis then forces r = 2, so ρ selects both rows z and κz.\n\nThe two columns of n are integral vectors. Their products with e_a and κe_a vanish, and the 2×2 block of their products with z and κz has determinant ±δ, which is invertible. Since κ is integral and its reduction s agrees and satisfies the fixing condition with norm at least x, A.38 gives x ≤ [δ]. Then (3.1) with x₀ = x, multiplied by Δ², gives x²Δ² ≤ d(y,v)·μ² as in (e). ∎\n\n### 3.3. Splitting a link against another\n\n**Proposition 3.3.** Let γ be a term over (c,s,c′) of level j with position κ, where s agrees and satisfies the fixing condition with norm at least x (an integer x ≥ 0). Let γ′ ∈ G(E) be arbitrary. Put Λ = link γ, Λ′ = link γ′, L_∩ = Λ ∩ Λ′, T° = T°(γ,γ′), and i = k+1 − dim L_∩. Then:\n(a) disc(L_c ∩ T°) > 0 and o(c,κ,T°) ≥ 1;\n(b) k ≤ dim T° + i + (j−ϱ)₊, and if i = 0 then L_∩ = Λ;\n(c) there are a basis M of L_∩, a matrix y with i columns in Λ, linearly independent modulo L_∩ and such that (M | y) is a basis of Λ, an adelic matrix z and v ∈ GL_i(𝔸_f), such that Mz + yv has integral lifts at c for γ and\n  (P(γ,γ′)·x′)²·d(y,v) ≤ G_j(γ)²,\nwhere x′ = x if j = ϱ+1 and i = 0, and x′ = 1 otherwise.\n\n*Proof.* Write Δ = Δ_j(γ) and μ = max(‖𝗀(γ)‖_∞, N^fΔ).\n\n(a′) *Decomposing the link.* Let L₀ = L_∩ ∩ ker L, and let m₀ be a basis of L₀. Write its columns as (p, p₂) with p, p₂ having columns in X₀.\n\nIsotropy of Λ gives Gram(p) = Gram(p₂), hence m₀*Q₁m₀ = Gram(p). This matrix is invertible by A.28, so p has independent columns. By definition T° is the span of p, so dim T° = dim L₀ =: t (A.9).\n\nApply A.10 with A = m₀*Q₁ and the columns of m₀ in L_∩. It gives u with columns in L_∩ that are Q₁-orthogonal to L₀, such that (m₀ | u) is a basis of L_∩ and no nonzero combination of u lies in L₀. Let r be the number of columns of u, and put M = (m₀ | u).\n\nApply A.10 again with A = M*Q₁ and the columns of M in Λ. It gives y with columns in Λ that are Q₁-orthogonal to L_∩, such that (M | y) is a basis of Λ and y is independent modulo L_∩. By A.25, y has (k+1) − dim L_∩ = i columns.\n\n(b′) *Lifting.* Theorem C applied to the basis (m₀ | u | y) of Λ gives e with (m₀|u|y)e having integral lifts and\n  d((m₀|u|y), e)·w₀² ≤ Δ²,  where w₀ = i_j(κ)i_j(κ⁻¹)𝔡(κ) > 0.\n\n(c′) *Splitting the discriminant.* Since M and y are Q₁-orthogonal, A.30 gives a₁, v, z such that M a₁ and Mz + yv have integral lifts and\n  d(M,a₁)·d(y,v) = d((M|y), e).\nSince m₀ and u are Q₁-orthogonal, A.30 applied to M a₁ gives a, b, z₂ such that m₀a and m₀z₂ + ub have integral lifts and\n  d(m₀,a)·d(u,b) = d(M,a₁).\n\n(d′) *The minor bound.* Lu has independent columns: if Lut = 0, then ut ∈ L_∩ ∩ ker L = L₀ = span(m₀), so t = 0. Since Lm₀ = 0, the family m₀z₂ + ub has integral lifts and L(m₀z₂ + ub) = (Lu)b. If i = 0, then L_∩ = Λ (equal dimensions) and dim(Λ ∩ ker L) + r = dim L₀ + r = k+1.\n\nProposition 3.2 therefore applies to (u, b) and gives r ≤ 1 + (j−ϱ)₊ and\n  (x′Δ)² ≤ d(u,b)·μ².\nWhen j = ϱ+1 and i = 0 we use part (iii); otherwise part (ii).\n\nCounting dimensions, k+1 = t + r + i ≤ dim T° + 1 + (j−ϱ)₊ + i, which proves (b). The last assertion of (b) was shown above.\n\n(e′) *The lattice of the common link.* The family m₀a has integral lifts at c for γ, and the first component of each of its columns lies in X₀ (its z-part vanishes). A.29 gives an integral n in lattice coordinates with:\n- h_lat(e_a,n) = h_lat(κe_a,n) = 0;\n- (h_lat(z,n), h_lat(κz,n)) = L(m₀a) = 0;\n- n_mid = H_c p a.\nBy A.23, (h_lat(κf_l, H_c p a))_l = −Σ_{a′≤ϱ} (h_lat(κf_l, e_{a′}))_l·(n_X)_{a′}. So every column of the matrix of products h_lat(κf_l, ·) applied to H_c p a lies in M′, because n_X is integral. Also H_c p a is integral.\n\nApply A.37 with V = T°, the t columns of p, the change of basis a, the class coordinates H_c (an isometry onto L_c, A.22), and K = M′. The quantity D of that lemma is\n  D = [det Gram(p)]·[det a]² = |N det(m₀*Q₁m₀)|·[det a]² = d(m₀,a)\n(by Lemma 0.1 and the description of d in §0.2). It is nonzero by A.28. The lemma gives disc(L_c∩T°) > 0, o(c,κ,T°) ≥ 1 (this is (a)), and\n  (disc(L_c∩T°)·o(c,κ,T°))² ≤ d(m₀,a).\n\n(f′) *Assembly.* Write P = P(γ,γ′) = disc·o·𝔡(κ). Using (e′), (d′), (c′) and (b′) in turn,\n  P²x′²·d(y,v)·Δ² = (disc·o)²·𝔡(κ)²·(x′Δ)²·d(y,v)\n    ≤ d(m₀,a)·𝔡(κ)²·d(u,b)·μ²·d(y,v)\n    = 𝔡(κ)²·μ²·d((m₀|u|y), e)\n    ≤ 𝔡(κ)²·μ²·Δ²/w₀²\n    = G_j(γ)²·Δ².\nSince Δ > 0 (A.32), dividing by Δ² proves (c), with z the adelic matrix from (c′). ∎\n\n### 3.4. The pair inequality\n\n**Proposition 3.4.** Let γ, γ′ be terms over the same (c,s,c′), both of level j, where s agrees and satisfies the fixing condition with norm at least x (an integer x ≥ 0). Then there is an integer i ≥ 0 such that:\n- k ≤ dim T°(γ,γ′) + i + (j−ϱ)₊;\n- i = 0 implies link γ = link γ′;\n- P(γ,γ′)·P(γ′,γ)·x′² ≤ (2/g)^{2if}·G_j(γ)·G_j(γ′), where x′ = x if j = ϱ+1 and i = 0, and x′ = 1 otherwise.\n\n*Proof.* (a) Let κ, κ′ be the positions of γ, γ′. Apply Proposition 3.3 to (γ,γ′) and to (γ′,γ). The intersection L_∩ = link γ ∩ link γ′ and the common link T° are the same for both orders, so both applications have the same i = k+1 − dim L_∩.\n\nWe obtain M, y, z, v for γ and M′, y′, z′, v′ for γ′ with\n  (P(γ,γ′)x′)²·d(y,v) ≤ G_j(γ)²  and  (P(γ′,γ)x′)²·d(y′,v′) ≤ G_j(γ′)².\nThe first two assertions are Proposition 3.3(b). For the second one, L_∩ = link γ gives link γ ⊆ link γ′, and both links have dimension k+1.\n\n(b) *Nondegeneracy.* We claim det(y*Fy′) ≠ 0. Suppose (y*Fy′)t = 0. Then y′t is F-orthogonal to the columns of y. It is also F-orthogonal to the columns of M, since these and y′t lie in the isotropic space link γ′ (A.24).\n\nSo y′t is F-orthogonal to all of link γ, and lies in link γ by A.26. Hence y′t ∈ L_∩, and t = 0 because y′ is independent modulo L_∩.\n\n(c) *Integrality and Liouville.* By the definition of integral lifts:\n- Mz + yv = ℓ_γ(t₁)w₁ with t₁ having columns in Y_γ and n₁ = C_c t₁ w₁ integral;\n- M′z′ + y′v′ = ℓ_{γ′}(t₂)w₂ with t₂ having columns in Y_{γ′} and n₂ = C_c t₂ w₂ integral.\n\nFor q₁ ∈ Y_γ and q₂ ∈ Y_{γ′}, all of q₁, q₂, γ⁻¹q₁, γ′⁻¹q₂ lie in X^⊥, and X is isotropic and orthogonal to W. Hence\n  F(ℓ_γ q₁, ℓ_{γ′} q₂) = h(q₁,q₂) − h(γ⁻¹q₁, γ′⁻¹q₂) = h(q₁, (1 − γγ′⁻¹)q₂).\nIn lattice coordinates this is n₁*·J_lat·(1 − κ₀)·n₂, where κ₀ = C_cγγ′⁻¹C_c⁻¹ is the position of γγ′⁻¹ for (c,c). By A.17 and A.18, γγ′⁻¹ is a term over (c, ss⁻¹, c) = (c, 1, c), so A.19 gives 1 − κ₀ ∈ g·M(Ô). By A.20 and A.5, the matrix g⁻¹·(Mz + yv)*F(M′z′ + y′v′) is integral.\n\nThe columns of M and M′ lie in link γ ∩ link γ′, and both links are isotropic. So all cross terms vanish, and the matrix equals v*·(g⁻¹y*Fy′)·v′. Its determinant δ is integral (A.6) and invertible, being a nonzero rational number times two units. Hence [δ] ≥ 1 (A.4).\n\nApply A.36 with Q = Q₁, a = g⁻¹y, b = Θy′, the factors v, v′, and x₀ = 1. By (0.1), a*Q₁b = g⁻¹y*Fy′, whose determinant is nonzero by (b). Also a*Q₁a = g⁻²·y*Q₁y and b*Q₁b = 4·y′*Q₁y′. Since [E:ℚ] = 2f, the norms of the i×i determinants pick up the factors g^{−4fi} and 4^{2fi}. Together with [det v]² and [det v′]², Liouville's inequality becomes\n  1 ≤ g^{−4fi}·4^{2fi}·d(y,v)·d(y′,v′) = (2/g)^{4fi}·d(y,v)·d(y′,v′).\n\n(d) *Conclusion.* Multiply the two inequalities of (a):\n  (P(γ,γ′)P(γ′,γ)x′²)² ≤ (P(γ,γ′)P(γ′,γ)x′²)²·(2/g)^{4fi}·d(y,v)d(y′,v′) ≤ (2/g)^{4fi}·(G_j(γ)G_j(γ′))².\nBoth sides are nonnegative, so taking square roots gives the claim. ∎\n\n## 4. Proof of Theorem 1\n\n**(a) Expanding the square.** Fix c, c′ and s ∈ Ω. The amplitudes of the terms of T over (c,s,c′) form a summable family (A.16). Grouping them by link gives A_T(c,s,c′) = Σ_Λ A_{T,Λ}(c,s,c′), hence ‖A_T‖ ≤ Σ_Λ ‖A_{T,Λ}‖ and\n  ‖A_T(c,s,c′)‖² ≤ Σ_{(Λ,Λ′)} ‖A_{T,Λ}(c,s,c′)‖·‖A_{T,Λ′}(c,s,c′)‖,\na sum of nonnegative terms.\n\nSplit the pairs into the diagonal pairs (Λ,Λ) with Λ ∈ R, which contribute Σ_{Λ∈R} ‖A_{T,Λ}‖², and the set 𝒫 of all other pairs. Summing over c, c′ and s ∈ Ω and using the hypothesis,\n  ν²·energy ≤ wν² + E₂,  where E₂ = Σ_{c,c′} Σ_{s∈Ω} Σ_{(Λ,Λ′)∈𝒫} ‖A_{T,Λ}‖·‖A_{T,Λ′}‖.\n\n**(b) Passing to pairs of terms.** By Lemma 2.1, T ∩ link⁻¹(Λ) is stable, and its elements have level j. Theorem A applied to it bounds ‖A_{T,Λ}(c,s,c′)‖ by ν·Σ_γ cs_j(G_j(γ)) over the near class representatives γ ∈ T over (c,s,c′) with link γ = Λ when s agrees; the norm is 0 when s does not agree.\n\nMultiplying two such bounds, each resulting term is indexed by (s, Λ, Λ′, γ, γ′). This index is determined by (γ, γ′): s is the reduction of the position of γ, and Λ = link γ, Λ′ = link γ′. Hence\n  E₂ ≤ ν²·Σ_{c,c′} Σ_{(γ,γ′)∈𝒬(c,c′)} cs_j(G_j(γ))·cs_j(G_j(γ′)),\nwhere 𝒬(c,c′) consists of the pairs of near class representatives in T for (c,c′) that are terms over (c,s,c′) for one common agreeing s ∈ Ω and satisfy (link γ, link γ′) ∈ 𝒫.\n\n**(c) The pointwise inequality.** For (γ,γ′) ∈ 𝒬(c,c′) we prove\n  cs_j(G_j(γ))·cs_j(G_j(γ′)) ≤ (C/τ³)·(W_j(γ,γ′) + W_j(γ′,γ)).   (4.1)\nLet i be given by Proposition 3.4 (with x = X), and let x′ be as there. Note that τ ≥ b ≥ 1000 by A.15 with exponent 1.\n\n*Step 1.* We show\n  τ⁴·D_j·(2τ²)^{(j−ϱ)₊}·κ_cod^i / x′^k ≤ C/τ³.   (4.2)\n- *j = ϱ+1, i = 0.* Then x′ = X, and link γ = link γ′ =: Λ by Proposition 3.4. Since (Λ,Λ) ∈ 𝒫, Λ ∉ R, so (iii) gives C ≥ τ¹²𝖽/X^k. The left side of (4.2) is 2τ⁶𝖽/X^k ≤ τ⁹𝖽/X^k ≤ C/τ³.\n- *j = ϱ+1, i ≥ 1.* Then x′ = 1. Since κ_cod ≤ 1 (A.13), κ_cod^i ≤ κ_cod. By A.14 and (i), the left side is at most 2τ⁶κ_cod𝖽 ≤ τ^{−3}·τ¹⁸κ_cod𝖽 ≤ τ^{−3}𝖽₁ ≤ C/τ³.\n- *j ≤ ϱ.* Then x′ = 1, (j−ϱ)₊ = 0 and κ_cod^i ≤ 1, so the left side is at most τ^{17−32j}𝖽₁.\n  - If j = 0, then γ is in normal form from index 0 and is a term over (c,s,c′) with s ∈ Ω. So (ii) gives τ¹⁷𝖽₁ ≤ τ^{−3}C.\n  - If j ≥ 1, then τ^{17−32j}𝖽₁ ≤ τ^{−15}𝖽₁ ≤ τ^{−3}C by (i), since 𝖽₁ ≥ 0.\n\n*Step 2: the squared estimate.* Use the following abbreviations:\n- G = G_j(γ) and G′ = G_j(γ′);\n- d₀ = disc(L_c∩T°), with T° = T°(γ,γ′);\n- o = o(c,κ,T°), o′ = o(c,κ′,T°), 𝔡 = 𝔡(κ), 𝔡′ = 𝔡(κ′);\n- P = P(γ,γ′) = d₀o𝔡 and P′ = P(γ′,γ) = d₀o′𝔡′.\nBy Proposition 3.3(a) and A.35, d₀ > 0, o, o′, 𝔡, 𝔡′ ≥ 1 and G, G′ > 0. So both pair weights are positive and given by the formula of §0.5 with i° = k − dim T°. Since [Ô^{m} : gÔ^{m}] = [g]^m = g^{2fm} (A.11, A.3), with m = m_j,\n  W_j(γ,γ′)·W_j(γ′,γ) = M_{i°}^{−2}·d₀^{−2(k+1)}·g^{−4fmk}·(oo′𝔡𝔡′)^{−k} = M_{i°}^{−2}·g^{−4fmk}·d₀^{−2}·(PP′)^{−k}.\nOn the other hand,\n  (cs_j(G)·cs_j(G′))² = τ⁸·D_j²·M₀^{−2}·g^{−4mkf}·(GG′)^{−(k+1)}.\nProposition 3.4 gives GG′ ≥ (g/2)^{2if}·PP′x′². Since PP′x′² ≥ d₀², it also gives GG′ ≥ (g/2)^{2if}·d₀². Using the first bound for k factors and the second for the last one,\n  (GG′)^{−(k+1)} ≤ (2/g)^{2if(k+1)}·(PP′)^{−k}·x′^{−2k}·d₀^{−2}.\nHence\n  (cs_j(G)·cs_j(G′))² ≤ [τ⁴·D_j·(2/g)^{if(k+1)}·x′^{−k}·M_{i°}/M₀]²·W_j(γ,γ′)·W_j(γ′,γ).\n\nIt remains to bound the bracket by C/τ³. First, M_{i°}/M₀ = (2τ²)^{i°} ≤ (2τ²)^{i+(j−ϱ)₊}, because i° ≤ i + (j−ϱ)₊ by Proposition 3.4 and 2τ² ≥ 1. Second, (2/g)^{f(k+1)} ≤ (b/g)^{fk}, because 2^{k+1} ≤ b^k ≤ g·b^k (as b ≥ 4 and g ≥ 1). Therefore (2/g)^{if(k+1)}·(2τ²)^i ≤ κ_cod^i. The bracket is thus at most τ⁴D_j(2τ²)^{(j−ϱ)₊}κ_cod^i/x′^k, which is at most C/τ³ by (4.2). So\n  (cs_j(G)·cs_j(G′))² ≤ (C/τ³)²·W_j(γ,γ′)·W_j(γ′,γ).\n\n*Step 3: removing the square.* The denominators of the two pair weights are positive; write u = W_j(γ,γ′) and v = W_j(γ′,γ) for the weights themselves. Step 2 gives the upper bound (C/τ³)²·uv for the square of the product of class sizes. Since (u+v)² − uv = (u−v)² + 3uv ≥ 0, we get (cs_j(G)cs_j(G′))² ≤ (C/τ³)²(u+v)². Taking nonnegative square roots (C ≥ 𝖽₁ ≥ 0) gives (4.1); this includes the case C = 0.\n\n**(d) Summation.** By (b), (4.1), the nonnegativity of the pair weights outside 𝒬, and Theorem B applied to both orders of the pair,\n  E₂ ≤ ν²·(C/τ³)·Σ_{c,c′} Σ_{γ,γ′} (W_j(γ,γ′) + W_j(γ′,γ)) ≤ ν²·(C/τ³)·4τ² = 4Cν²/τ.\nDividing (a) by ν² > 0 gives energy ≤ w + 4C/τ.\n\nFinally, since b ≥ 4, 4·b³⁰·4^{ϱ+1−j} ≤ b^{ϱ+32−j}. We have ϱ+32−j ≤ ϱ+32 ≤ 10⁵n⁹f because ϱ ≤ n and n, f ≥ 1, so b^{ϱ+32−j} ≤ τ by A.15. Hence 4C/τ ≤ C/(b³⁰·4^{ϱ+1−j}). ∎\n\n**Remarks.** At the top level, Lemma 3.1 makes the minor bound an identity: |N det(Lε)|·Δ_{ϱ+1}² = ‖𝗀‖_∞². The class gauge's maximum of ‖𝗀‖_∞ and N^fΔ_j is therefore exactly what the transverse part of the link costs. The factor (2/g)^{2if} in Proposition 3.4 records the gain from congruence: two congruent terms differ by an element of the principal level, which makes their link-form pairing divisible by g.",
 "appendix": [
  {
   "label": "A.1",
   "statement": "For a CM field E and a ∈ E, |N_{E/ℚ}(a)| = ∏_v |a|_v², the product over the infinite places, with one complex embedding chosen from each conjugate pair.",
   "proof": "",
   "level": 0
  },
  {
   "label": "A.2",
   "statement": "Every embedding σ of the CM field E into ℂ commutes with complex conjugation: σ(ā) is the complex conjugate of σ(a).",
   "proof": "",
   "level": 0
  },
  {
   "label": "A.3",
   "statement": "For a positive integer n, [Ô : nÔ] = n^{[E:ℚ]}.",
   "proof": "",
   "level": 0
  },
  {
   "label": "A.4",
   "statement": "If a finite idele a is integral (a ∈ Ô ∩ 𝔸_f^×), then [a] ≥ 1; indeed [a] = #(Ô/aÔ) is a positive integer.",
   "proof": "",
   "level": 0
  },
  {
   "label": "A.5",
   "statement": "The product of two matrices with entries in Ô has entries in Ô.",
   "proof": "",
   "level": 0
  },
  {
   "label": "A.6",
   "statement": "The determinant of a square matrix with entries in Ô lies in Ô.",
   "proof": "",
   "level": 0
  },
  {
   "label": "A.7",
   "statement": "An element of an integral level group, such as the lattice stabiliser, is represented by a matrix with integral entries.",
   "proof": "",
   "level": 0
  },
  {
   "label": "A.8",
   "statement": "The columns of a matrix over a field are linearly dependent if and only if all its maximal minors vanish. Equivalently, a matrix with r ≤ (number of rows) independent columns has an r×r minor that is nonzero.",
   "proof": "",
   "level": 0
  },
  {
   "label": "A.9",
   "statement": "If a matrix v over E has a left inverse, then the span of its columns has dimension equal to the number of its columns.",
   "proof": "If zv = 1 and vt = 0, then t = zvt = 0, so the columns are independent and form a basis of their span.",
   "level": 1
  },
  {
   "label": "A.10",
   "statement": "Let A be a matrix over E and x a matrix whose columns lie in a subspace L, with A·x square and invertible. Then there is a matrix y, whose columns form a basis of L ∩ ker A (so s := dim(L ∩ ker A) is the number of columns of y), such that the columns of x and y together form a basis of L, and yt ∈ span(x) only for t = 0.",
   "proof": "Put C = (Ax)⁻¹A. For l ∈ L, l − xCl lies in L and A(l − xCl) = Al − Al = 0, so L = span(x) + (L ∩ ker A). If xt ∈ ker A then (Ax)t = 0 and t = 0, so the sum is direct and the columns of x are independent. Taking y to be a basis of L ∩ ker A, (x | y) is a basis of L. If yt = xt′, then 0 = Ayt = Axt′ gives t′ = 0, and then t = 0 by independence of y.",
   "level": 1
  },
  {
   "label": "A.11",
   "statement": "For a finite idele a and m ≥ 0, the index of a·Ô^m in Ô^m equals [Ô : aÔ]^m.",
   "proof": "a·Ô^m = (aÔ)^m, and the index of a product of submodules in a product is the product of the indices.",
   "level": 1
  },
  {
   "label": "A.12",
   "statement": "The level N is a rational prime.",
   "proof": "",
   "level": 1
  },
  {
   "label": "A.13",
   "statement": "For an admissible datum, the codimension factor κ_cod = (b/g)^{kf}·2τ² is at most 1.",
   "proof": "This is hypothesis (9) in the definition of an admissible datum.",
   "level": 1
  },
  {
   "label": "A.14",
   "statement": "For an admissible datum, τ¹⁸·κ_cod·𝖽 ≤ 𝖽₁.",
   "proof": "This is hypothesis (8) in the definition of an admissible datum.",
   "level": 1
  },
  {
   "label": "A.15",
   "statement": "If e is a natural number with e ≤ 10⁵·n⁹·f, then b^e ≤ τ.",
   "proof": "The standing size bounds give 10⁵·n⁹ ≤ k/4 and b ≥ 1000. Hence e ≤ kf/4, and since b ≥ 1, b^e ≤ b^{kf/4} = τ.",
   "level": 1
  },
  {
   "label": "A.16",
   "statement": "Under the standing hypotheses, for any set T of rational elements, the amplitudes of the terms of T over (c,s,c′) form a summable family.",
   "proof": "The norm of each amplitude is at most its absolute amplitude. The absolute amplitudes over all terms over (c,s,c′) have finite sum for the cut Bessel functions; this is the finiteness of absolute amplitude sums established with the cut-off. So the family is absolutely summable in a finite-dimensional space.",
   "level": 1
  },
  {
   "label": "A.17",
   "statement": "If γ is a term over (c,s,c′) and γ′ a term over (c′,s′,c″), then γγ′ is a term over (c, ss′, c″).",
   "proof": "The position of γγ′ for (c,c″) is C_cγC_{c′}⁻¹·C_{c′}γ′C_{c″}⁻¹ = κκ′. This is a product of integral elements of the lattice stabiliser, and reduction is multiplicative.",
   "level": 1
  },
  {
   "label": "A.18",
   "statement": "If γ is a term over (c,s,c′), then γ⁻¹ is a term over (c′, s⁻¹, c).",
   "proof": "The position of γ⁻¹ for (c′,c) is C_{c′}γ⁻¹C_c⁻¹ = κ⁻¹, which lies in the lattice stabiliser and has reduction s⁻¹.",
   "level": 1
  },
  {
   "label": "A.19",
   "statement": "The principal level subgroup, consisting of the elements of the lattice stabiliser whose reduction at every chosen place above g is trivial, equals the level-g unitary subgroup of the lattice, consisting of the integral κ₀ in the lattice stabiliser with g⁻¹(κ₀ − 1) integral. In particular two positions with the same reduction differ by such an element.",
   "proof": "For an integral matrix B, g⁻¹B is integral if and only if B reduces to 0 at every chosen place above g. Apply this to B = κ₀ − 1.",
   "level": 1
  },
  {
   "label": "A.20",
   "statement": "The lattice middle Gram matrix T_lat has entries in Ô and determinant in Ô^×.",
   "proof": "This is the self-duality of Λ₀ built into the adapted basis B₀ (the rational basis with e_{k₀} replaced by e_{k₀}/π̄ + z/N). It is recorded with the construction of the lattice middle Gram matrix: the middle block of B₀*JB₀ is integral with unit determinant at every finite place.",
   "level": 1
  },
  {
   "label": "A.21",
   "statement": "For every class c and vectors q, q′, h(q,q′) = (C_cq)*·J_lat·(C_cq′); that is, the class coordinates carry the rational Gram matrix J to J_lat.",
   "proof": "With C_c = (h_cB₀)⁻¹ and J_lat = B₀*JB₀, we get (C_cq)*J_lat(C_cq′) = q*·h_c^{−*}·J·h_c⁻¹·q′ = q*Jq′, because h_c is unitary for J.",
   "level": 1
  },
  {
   "label": "A.22",
   "statement": "The class coordinates H_c on X₀ carry the Gram matrix of h₀ to the Gram matrix of the X₀-part L_c of the lattice of c; that is, H_c is an isometry of (X₀ ⊗ 𝔸_f, h₀) onto the middle coordinates of L_c.",
   "proof": "H_c is the restriction of C_c to X₀ followed by taking middle coordinates. Apply A.21 to vectors of X₀, which are orthogonal to X and X*.",
   "level": 1
  },
  {
   "label": "A.23",
   "statement": "Let κ preserve J_lat, and let n (in lattice coordinates) satisfy h_lat(e_a,n) = h_lat(κe_a,n) = 0 for a ≤ ϱ and h_lat(z,n) = h_lat(κz,n) = 0. Then for every frame index l,\n Σ_{a≤ϱ} h_lat(κf_l, e_a)·(−(n_X)_a) = h_lat(κf_l, n_mid),\nwhere n_mid is the middle part of n.",
   "proof": "Since h_lat(e_a, n) is the e*_a-coordinate of n, the hypothesis gives n_{X*} = 0. Hence h_lat(κf_l, n) = Σ_a h_lat(κf_l, e_a)(n_X)_a + h_lat(κf_l, n_mid). For l ≤ ϱ the left side vanishes by hypothesis, and for l = ϱ+1 (κz) it also vanishes. Rearranging gives the identity.",
   "level": 1
  },
  {
   "label": "A.24",
   "statement": "link γ is isotropic for the link form: F(p,q) = 0 for all p, q ∈ link γ.",
   "proof": "Let p = ℓ_γ(y) and q = ℓ_γ(y′) with y, y′ ∈ Y_γ. Then y, y′, γ⁻¹y, γ⁻¹y′ ∈ X^⊥ = X ⊕ W, and X is isotropic and orthogonal to W, so h([y],[y′]) = h(y,y′) and h([γ⁻¹y],[γ⁻¹y′]) = h(γ⁻¹y, γ⁻¹y′). These are equal because γ is unitary.",
   "level": 1
  },
  {
   "label": "A.25",
   "statement": "link γ has dimension k+1.",
   "proof": "dim V = 2ϱ + k + 1. Since h is nondegenerate, dim Y_γ = dim V − dim(X + γX) = k + 1 + dim(X ∩ γX). The kernel of ℓ_γ on Y_γ consists of the y with y ∈ X and γ⁻¹y ∈ X, i.e. it is X ∩ γX. This space is contained in Y_γ because X and γX are isotropic. Hence dim link γ = k+1.",
   "level": 1
  },
  {
   "label": "A.26",
   "statement": "A vector of W ⊕ W lies in link γ if and only if it is F-orthogonal to link γ; that is, link γ is a maximal isotropic subspace for F.",
   "proof": "By A.24, link γ is contained in its F-orthogonal. F is nondegenerate on W ⊕ W, which has dimension 2k+2, so the orthogonal has dimension 2k+2 − (k+1) = k+1 by A.25. Hence the two spaces are equal.",
   "level": 1
  },
  {
   "label": "A.27",
   "statement": "The link metric Q₁ is positive definite at every infinite place.",
   "proof": "By the explicit formula in §0.2, Q₁(p,p) = ½h₀(x₁) + ½h₀(x₂) + (N/2)(|α₁|² + |α₂|²) for p = (x₁+α₁z, x₂+α₂z). Here h₀ is positive definite at every infinite place and N > 0.",
   "level": 1
  },
  {
   "label": "A.28",
   "statement": "If a matrix v over E with columns in W ⊕ W has a left inverse, then det(v*Q₁v) ≠ 0.",
   "proof": "The columns of v are independent. At any infinite place σ, σ(v*Q₁v) = σ(v)*σ(Q₁)σ(v) by A.2, and this is positive definite by A.27. So its determinant is positive and the determinant of v*Q₁v is nonzero.",
   "level": 1
  },
  {
   "label": "A.29",
   "statement": "Let γ be a term over (c,s,c′) with position κ, and let m have integral lifts at c for γ. Then there is an integral matrix n in lattice coordinates such that:\n(i) h_lat(e_a,n) = h_lat(κe_a,n) = 0 for a ≤ ϱ;\n(ii) (h_lat(z,n), h_lat(κz,n)) = L·m;\n(iii) if the first component of each column of m lies in X₀, say equal to the columns of p, then n_mid = H_c·p.",
   "proof": "Write m = ℓ_γ(t)·w with t having columns in Y_γ and n := C_c t w integral. Since C_c is an isometry fixing e_a and z and κ = C_cγC_{c′}⁻¹ with C_{c′} fixing e_a and z, we have h_lat(e_a, n) = h(e_a, tw) = 0 and h_lat(κe_a, n) = h(γe_a, tw) = 0. By Lemma 2.2, (h_lat(z,n), h_lat(κz,n)) = (h(z,tw), h(γz,tw)) = L(ℓ_γ(tw)) = L·m. For (iii): the columns of tw are orthogonal to X and have W-component p, so they lie in X ⊕ X₀. The block form of C_c with respect to X ⊕ (middle) ⊕ X* has middle block H_c on X₀, so n_mid = H_c p.",
   "level": 1
  },
  {
   "label": "A.30",
   "statement": "Let m, y be matrices over E with m*Q₁y = 0, and let (m | y)·f have integral lifts at c for γ, with f ∈ GL(𝔸_f). Then there are invertible adelic a, v and an adelic z such that m·a and m·z + y·v have integral lifts at c for γ and d(m,a)·d(y,v) = d((m|y), f).",
   "proof": "By the Iwasawa decomposition of GL(𝔸_f) with respect to the block-upper-triangular parabolic, there is U ∈ GL(Ô) with f·U = (a, z; 0, v) block upper triangular. Then (m|y)·f·U = (m·a | m·z + y·v), and its columns have integral lifts because right multiplication by the integral matrix U preserves integral lifts. Since m and y are Q₁-orthogonal, det((m|y)*Q₁(m|y)) = det(m*Q₁m)·det(y*Q₁y). Also [det f] = [det fU] = [det a]·[det v], because det U is a unit of Ô. Multiplying gives the identity.",
   "level": 1
  },
  {
   "label": "A.31",
   "statement": "If γ has level j, so does γ⁻¹.",
   "proof": "Z(γ⁻¹) = (h(f_a, γ⁻¹f_b)) = (h(γf_a, f_b)) is the conjugate transpose of Z(γ). Hence D_l(γ⁻¹) = D̄_l(γ) and 𝗀(γ⁻¹) = 𝗀(γ), so conditions (2) and (3) carry over. For (1): applying γ⁻¹ to Σx_b f_b = Σy_b γf_b gives Σ y_b f_b = Σ x_b γ⁻¹f_b. Multiplying by c̄ (cc̄ = 1) gives top coefficients c̄ and 1.",
   "level": 1
  },
  {
   "label": "A.32",
   "statement": "If γ has level j, then Δ_j(γ) > 0.",
   "proof": "D_j(γ) ≠ 0 by level condition (2), so |N_{E/ℚ}D_j(γ)| > 0.",
   "level": 1
  },
  {
   "label": "A.33",
   "statement": "If γ has level j, then link γ contains a vector (a − z, u·z) with a ∈ X₀ and u ∈ E such that 𝗀(γ) = D_j·D̄_j·(1 − uū).",
   "proof": "A vector q′ ∈ V with γ⁻¹q′ = Σ_b β_b f_b has q′ ⊥ γX, because the frame is orthogonal to X. It satisfies q′ ⊥ X exactly when (Z(γ)β)_a = 0 for a ≤ ϱ, and then [γ⁻¹q′] = β_{ϱ+1}z and h(z,q′) = (Z(γ)β)_{ϱ+1}.\nCase j = ϱ+1: D_{ϱ+1} = det Z(γ) ≠ 0, so by Cramer's rule there is β with Z(γ)β = N·e_{ϱ+1} and β_{ϱ+1} = N·D_ϱ/D_{ϱ+1} =: u. Then h(z,q′) = N forces the z-coefficient of [q′] to be −1, so ℓ_γ(q′) = (a − z, uz) for some a ∈ X₀, and D_{ϱ+1}D̄_{ϱ+1}(1 − uū) = D_{ϱ+1}D̄_{ϱ+1} − N²D_ϱD̄_ϱ = 𝗀(γ).\nCase j ≤ ϱ: by A.31 and normal form of γ⁻¹ at the index ϱ of z, scaled by −1, there are coefficients with q′ := −z + Σ_{b<ϱ} y_b e_b and γ⁻¹q′ = −cz + Σ_{b<ϱ} x_b e_b. Both lie in X^⊥, so q′ ∈ Y_γ and ℓ_γ(q′) = (−z, −cz). With a = 0 and u = −c, uū = 1, so D_jD̄_j(1 − uū) = 0 = 𝗀(γ) by level condition (3).",
   "level": 1
  },
  {
   "label": "A.34",
   "statement": "Lifting lemma. Let γ be a term over (c,s,c′) of level j with position κ, and put w₀ = i_j(κ)·i_j(κ⁻¹)·𝔡(κ). Then w₀ ≠ 0. Moreover, for every matrix v over E whose columns form a basis of link γ, there is an invertible adelic e such that ve has integral lifts at c for γ and d(v,e)·w₀² ≤ Δ_j(γ)².",
   "proof": "This is Theorem C. It is proved in its own section, where the integral vectors orthogonal to X and κX are shown to map onto a lattice in the link whose discriminant is computed by the leading minor of Z(κ), up to the row and saturation indices. The proof is not repeated here.",
   "level": 2
  },
  {
   "label": "A.35",
   "statement": "If γ is a term over (c,s,c′) of level j with position κ, then i_j(κ) ≥ 1 and 𝔡(κ) ≥ 1 (in particular both are finite), and G_j(γ) > 0.",
   "proof": "Apply Theorem C (A.34) to any basis of link γ: the product w₀ = i_j(κ)i_j(κ⁻¹)𝔡(κ) is nonzero. Each factor is an index of lattices, hence a natural number, and is therefore at least 1. Finally G_j(γ) ≥ N^fΔ_j(γ)/(i_j(κ)i_j(κ⁻¹)) > 0 by A.32.",
   "level": 1
  },
  {
   "label": "A.36",
   "statement": "Let Q be a hermitian matrix over E that is positive definite at every infinite place. Let a, b be matrices over E with the same number of columns and det(a*Qb) ≠ 0, and let v, v′ be invertible finite adelic matrices. Put δ = det(v*·(a*Qb)·v′). If 0 ≤ x and (δ invertible implies x ≤ [δ]), then\n x² ≤ [det v]²·|N_{E/ℚ} det(a*Qa)|·|N_{E/ℚ} det(b*Qb)|·[det v′]².",
   "proof": "δ = (conjugate of det v)·det(a*Qb)·det v′ is invertible, so x ≤ [δ] = [det v]·|N det(a*Qb)|·[det v′] by Lemma 0.1 and [ā] = [a]. At each infinite place σ, A.2 gives σ(a*Qb) = σ(a)*σ(Q)σ(b). The block matrix (σa | σb)*σ(Q)(σa | σb) is positive semidefinite, so |σ det(a*Qb)|² ≤ σ det(a*Qa)·σ det(b*Qb) (Cauchy–Schwarz for Gram determinants). Taking the product over infinite places with A.1, |N det(a*Qb)|² = ∏_σ |σ det(a*Qb)|⁴ ≤ ∏_σ (σ det(a*Qa)·σ det(b*Qb))² = |N det(a*Qa)|·|N det(b*Qb)|. Squaring x ≤ [δ] gives the claim.",
   "level": 1
  },
  {
   "label": "A.37",
   "statement": "Let V ⊂ X₀ be a subspace of dimension t, x a matrix over E with t columns in V, and a ∈ GL_t(𝔸_f) with D := [det Gram(x)]·[det a]² ≠ 0. Let H = H_c, let m_V be the sublattice basis of V (an Ô-basis of {q ∈ V ⊗ 𝔸_f : Hq integral}), let Y be an 𝔸_f-linear map, and let K be an Ô-module. Suppose Hxa is integral and the columns of YHxa lie in K. Put d = disc(L_c ∩ V) = [det Gram(m_V)]^{1/2} and i = [M : M ∩ K] with M the Ô-span of the columns of YHm_V. Then (d·i)² ≤ D, d > 0 and i ≥ 1.",
   "proof": "The columns of x lie in V, so x = y_V B for an E-basis y_V of V and a matrix B over E. Since H x a is integral, the columns of xa lie in the lattice with basis m_V, so xa = m_V A with A integral, because Hm_V has an integral left inverse. Then D = [det(A*Gram(m_V)A)] = [det A]²·d². As D ≠ 0, A is invertible and d > 0. The Ô-span of the columns of YHm_V·A lies in M ∩ K, and Ô^t → M (t ↦ YHm_V t) is onto. Hence i ≤ [Ô^t : AÔ^t] = [det A] (standard elementary-divisor fact), and i ≥ 1 as an index. So (d·i)² ≤ d²[det A]² = D.",
   "level": 1
  },
  {
   "label": "A.38",
   "statement": "Let κ be an integral element of the lattice stabiliser whose reduction s agrees and satisfies the fixing condition with norm at least x (x ≥ 0). Let t₁, t₂ be integral vectors in lattice coordinates whose products with e_a and κe_a vanish for all a ≤ ϱ. Let δ be the determinant of the 2×2 matrix of their products with z and κz (rows in either order). If δ is invertible, then x ≤ [δ].",
   "proof": "Let A be the set of chosen primes from the fixing condition, with ∏_{𝔭∈A} Nm 𝔭 ≥ x, and for 𝔭 ∈ A let v_𝔭 ≠ 0 be a vector of the span of the frame modulo 𝔭 with s·v_𝔭 = v_𝔭.\n\nReduction to δ ∈ 𝔭. Since δ is integral and invertible, [δ] = #(Ô/δÔ). By the Chinese remainder theorem Ô → ∏_{𝔭∈A} O/𝔭 is onto, and the target has ∏ Nm 𝔭 ≥ x elements (the residue field at a chosen place above a level prime q has q elements). So it suffices to show δ ∈ 𝔭 for every 𝔭 ∈ A.\n\nSetup. Fix 𝔭 ∈ A, write bars for reduction modulo 𝔭, and suppose δ ∉ 𝔭. We prove by descending induction on the frame index a ∈ {0,…,ϱ} the claim:\n (∗_a) whenever Σ_b x_b f_b = Σ_b y_b κ̄f_b over O/𝔭, we have x_a = 0 (and for a = ϱ also y_ϱ = 0).\nApplied with x = y the coordinates of v_𝔭, this gives v_𝔭 = 0, a contradiction.\n\nTop index (z). Pair the relation with t̄₁ and t̄₂. The products of t_i with e_b and κe_b vanish for b < ϱ, so x̄_ϱ·(z,t_i) − ȳ_ϱ·(κz,t_i) = 0 for i = 1, 2. The coefficient matrix has determinant ±δ̄ ≠ 0, so x_ϱ = y_ϱ = 0.\n\nStep from a+1 to a (a < ϱ). Let x, y satisfy the relation. By induction x_b = 0 for b > a, and y_ϱ = 0. Let x⁺ = (0, x₀, …, x_{ϱ−1}) and y⁺ = (0, y₀, …, y_{ϱ−1}) be the shifted vectors, and let U = ⟨f_b : b ≤ a⟩ + ⟨κ̄f_b : b < ϱ⟩.\n\nClaim (†): every linear form μ vanishing on U satisfies μ(Σ x⁺_b f_b) = μ(Σ y⁺_b κ̄f_b). Given (†), the vector Σx⁺_b f_b − Σy⁺_b κ̄f_b lies in U. Hence there are x″, y″ with Σx″_b f_b = Σy″_b κ̄f_b and x″_b = x⁺_b for b > a. In particular x″_{a+1} = x_a, so x_a = 0 by (∗_{a+1}).\n\nProof of (†). Lift x, y, μ to Ô so that the lifts reduce to x, y, μ at 𝔭 and to 0 at the other chosen places. Since x is supported on indices ≤ a and μ vanishes on f_b for b ≤ a, the Eichler construction gives, for every r ∈ Ô, an integral point u of 𝖴 with the following properties (it uses an element τ₀ ∈ Ô with τ₀ + τ̄₀ = 1, available because E is stably unramified). Its reduction at 𝔭 is 1 + r̄·x̄⊗μ, where x̄ = Σx_b f_b; its reduction at the other chosen places is 1; and its simple-root sum is r·α with α = Σ_b x̃_b μ̃(f_{b+1}). Likewise, from y (supported below ϱ) and the form μ∘κ (vanishing on f_b for b < ϱ) one gets u′ ∈ 𝖴 with reduction 1 + r̄·ȳ⊗(μκ̄) and simple-root sum r·α′, α′ = Σ_b ỹ_b μ̃(κf_{b+1}). The relation says κ̄ȳ = x̄. Hence ū·s = κ̄ + r̄·x̄⊗(μκ̄) = κ̄(1 + r̄·ȳ⊗(μκ̄)) = s·ū′. Since s agrees, the unipotent character takes equal values: ψ(r·(α − α′)) = 1 for all r, where ψ is the additive character defining it. By the self-duality of ψ this forces g⁻¹(α − α′) to be integral, i.e. α ≡ α′ modulo every chosen place above g, in particular modulo 𝔭. This congruence is exactly (†).",
   "level": 2
  }
 ],
 "correspondence": [
  {
   "human": "Theorem 1",
   "lean": "Filling.energy_le_of_level_pairs (energy over Ω compared with w + C / b^30 / 4^(j.rev); j.rev = ϱ+1−j). Link energy and pair sums are handled in extended nonnegative reals, where all families are summable; the proof converts back to reals after writing the energy numerator as a finite sum of nonnegative terms. The link-energy hypothesis is linkEnergy T Ω R ≤ ENNReal.ofReal (w·ν²) together with 0 ≤ w; condition (ii) is the antecedent ∃ γ ∈ T, ∃ c c', ∃ s ∈ Ω, γ ∈ termsOver c s c' ∧ IsNormalForm 0 γ."
  },
  {
   "human": "Theorem A (class-size bound)",
   "lean": "Filling.enorm_amplitudeSum_le_classSize"
  },
  {
   "human": "Theorem B (total pair weight)",
   "lean": "Filling.sum_pairWeight_le"
  },
  {
   "human": "Theorem C (lifting lemma) = A.34",
   "lean": "Filling.exists_lifts_linkDiscSq_le"
  },
  {
   "human": "Proposition 3.2 (minor bound)",
   "lean": "Filling.minorNorm_sq_le_linkDiscSq_mul (the hypothesis hp with free index i encodes (iii)). The cases r = 0, 1 use the empty and singleton determinant formulas; for r = 2 the injective row choice ρ is promoted to a bijection since both index sets have two elements."
  },
  {
   "human": "Proposition 3.3 (splitting a link against another)",
   "lean": "Filling.exists_link_split_le_classGauge"
  },
  {
   "human": "Proposition 3.4 (pair inequality)",
   "lean": "Filling.pairInvariant_mul_le"
  },
  {
   "human": "Lemma 0.1 ([a] = |N a| for a ∈ E^×)",
   "lean": "genIndex_algebraMap"
  },
  {
   "human": "Lemma 2.1 (link invariant under 𝖴)",
   "lean": "Filling.link_besselU_mul"
  },
  {
   "human": "Lemma 2.2 (z-pairing via frame pair)",
   "lean": "Filling.framePair_last_eq_zFormPair_mul"
  },
  {
   "human": "Lemma 3.1(a) test vectors ε₁, ε₂ and ε",
   "lean": "Filling.HasLevel.exists_mem_link_termDisc_eq applied to γ and γ⁻¹ (via Filling.HasLevel.inv); the matrix ε in the proof of minorNorm_sq_le_linkDiscSq_mul"
  },
  {
   "human": "generalised index [·] (0 on non-invertible adeles)",
   "lean": "genIndex"
  },
  {
   "human": "link γ, ℓ_γ",
   "lean": "link, linkMatrix"
  },
  {
   "human": "link form F, link metric Q₁, z-pairing L",
   "lean": "Filling.linkForm, Filling.linkMetric, Filling.zFormPair (S.ratMiddle E); in lattice coordinates zFormPair (S.latMiddle _)"
  },
  {
   "human": "Θ (involution with Q₁Θ = F, Θ*F = 4Q₁)",
   "lean": "diagonal (S.linkForm.diag / S.linkMetric.diag) in pairInvariant_mul_le"
  },
  {
   "human": "Gram(p) for X₀-matrices",
   "lean": "pᴴ * p in the rational middle coordinates (mᴴ·linkMetric·m = pᴴ·p)"
  },
  {
   "human": "squared link discriminant d(v,e)",
   "lean": "Filling.linkDiscSq"
  },
  {
   "human": "integral lifts at c for γ",
   "lean": "Filling.HasIntegralLifts"
  },
  {
   "human": "class coordinates C_c, H_c, J_lat, T_lat",
   "lean": "Filling.classCoord, Filling.classCoordX₀, (S.latMiddle _).splitGram, Filling.latMiddle"
  },
  {
   "human": "position κ; term over (c,s,c′)",
   "lean": "Filling.termPosition; Filling.termsOver"
  },
  {
   "human": "frame products Z, leading minor D_j, Δ_j, 𝗀, ‖𝗀‖_∞",
   "lean": "Filling.frameProducts / Shape.Form.frameGram, leadingMinor, Filling.minorNorm, Filling.termDisc, Filling.termDiscNorm"
  },
  {
   "human": "level, normal form",
   "lean": "Filling.HasLevel, IsNormalForm"
  },
  {
   "human": "row index, saturation index, frame-value index (a = 1), lattice discriminant, sublattice basis",
   "lean": "Filling.xRowsIndex, Filling.saturationIndex, Filling.frameValueIndex, Filling.latticeDisc / Filling.sublatticeDisc, Filling.sublatticeBasis"
  },
  {
   "human": "class gauge, class size, pair invariant, common link",
   "lean": "Filling.classGauge, Filling.classSize, Filling.pairInvariant, commonLink"
  },
  {
   "human": "pair weight W_j, term weight, count weight M_i, codimension factor",
   "lean": "Filling.pairWeight, Filling.termWeight, Filling.invPowWeight, Filling.countWeight, Filling.codimFactor"
  },
  {
   "human": "τ, 𝖽, 𝖽₁, ν, b, g, N",
   "lean": "Filling.tailScale, Filling.mainEnergy, Filling.besselEnergy, Filling.unipCovolume, Filling.b, Filling.g, Filling.N"
  },
  {
   "human": "amplitude sum, energy, link energy, stable set",
   "lean": "Filling.amplitudeSum, Filling.energy, Filling.linkEnergy, Filling.IsStable"
  },
  {
   "human": "fixing condition, agreeing, near class representative, congruent terms",
   "lean": "Filling.FixesNormAtLeast, Filling.Agrees, Filling.IsNearRep, Filling.CongruentTerms"
  },
  {
   "human": "§4(a) grouping by link",
   "lean": "HasSum.tsum_fiberwise with the map link ∘ val; subtype equivalences identify fibres with link blocks and the selected diagonal pairs with R (Equiv.Set.image)"
  },
  {
   "human": "§4(c) Step 1 inequality (4.2)",
   "lean": "the local claim H in energy_le_of_level_pairs (case split by lastCases on j and on i)"
  },
  {
   "human": "positivity facts used in divisions",
   "lean": "Filling.of_size_bounds, nonempty class space, Filling.HasLevel.minorNorm_pos, nonzero product of row and saturation indices; C ≥ 0 from besselEnergy ≥ 0"
  }
 ],
 "key_formulas": [
  "‖A_T(c,s,c′)‖² ≤ Σ_{(Λ,Λ′)} ‖A_{T,Λ}(c,s,c′)‖·‖A_{T,Λ′}(c,s,c′)‖",
  "cs_j(G_j(γ))·cs_j(G_j(γ′)) ≤ (C/τ³)·(W_j(γ,γ′) + W_j(γ′,γ))   (4.1)",
  "P(γ,γ′)·P(γ′,γ)·x′² ≤ (2/g)^{2if}·G_j(γ)·G_j(γ′),  k ≤ dim T° + i + (j−ϱ)₊",
  "Lε = ε*Q₁ε = N·(1, −ū; −u, 1),  𝗀(γ) = D_j·D̄_j·(1 − uū),  |N_{E/ℚ} det(Lε)|·Δ_{ϱ+1}(γ)² = ‖𝗀(γ)‖_∞²",
  "1 ≤ (2/g)^{4fi}·d(y,v)·d(y′,v′)",
  "energy ≤ w + 4C/τ ≤ w + C/(b³⁰·4^{ϱ+1−j})"
 ],
 "proof_outline": "Notation: k = |κ|, f = number of infinite places, τ = b^{kf/4}, ν the unipotent covolume, κ_cod = (b/g)^{kf}·2τ² the codimension factor, D_j = 𝖽 if j = ϱ+1 and D_j = τ^{13−32j}·𝖽₁ if j ≤ ϱ. For a term γ over (c, s, c′) write G(γ) for its class gauge at level j (relative to c, c′), cs(G) for the class size at level j, pw(γ, γ′) for the pair weight at level j, P(γ, γ′) for the pair invariant, and Δ_j(γ) = |N_{E/ℚ}(D_j(Z(γ)))|/N^{2f(j−ϱ)₊} for the normalised leading minor. The standing hypotheses give b ≥ 4, hence τ ≥ b ≥ 4. Links live in two copies of X₀ ⊕ Ez; Q₁ denotes the link metric (positive definite at every infinite place) and every link is isotropic for the link form.\n\nStep 1 (sorting by link). For fixed c, c′ and s, the amplitudes of the terms of T over (c, s, c′) form a summable family, so A_T(c, s, c′) = Σ_Λ A_{T_Λ}(c, s, c′), where T_Λ is the set of elements of T with link Λ. Each T_Λ is again stable (multiplying γ on either side by rational points of the Bessel unipotent group does not change its link) and all its elements have level j. By the triangle inequality ‖A_T(c,s,c′)‖² ≤ Σ_{(Λ,Λ′)} ‖A_{T_Λ}(c,s,c′)‖·‖A_{T_Λ′}(c,s,c′)‖. Split the pairs into the diagonal pairs (Λ, Λ) with Λ ∈ R and the others. Summed over c, c′ and s ∈ Ω, the diagonal part is exactly the total link energy over Ω and R, hence ≤ w·ν². It remains to show that the off-diagonal part, summed over c, c′ and s ∈ Ω, is at most ν²·C/(b³⁰·4^{ϱ+1−j}).\n\nStep 2 (class-size bound on each factor). By the class-size bound, ‖A_{T_Λ}(c,s,c′)‖ vanishes unless s agrees, and is at most Σ ν·cs(G(γ)) over the near class representatives γ ∈ T_Λ over (c, s, c′). So the off-diagonal part is at most ν² times the sum, over c, c′, s ∈ Ω agreeing, and pairs (γ, γ′) of near class representatives of T over (c, s, c′) not with link γ = link γ′ ∈ R, of cs(G(γ))·cs(G(γ′)). Since s is the reduction of the position of γ, forgetting s is injective, and we may sum over all c, c′, γ, γ′.\n\nStep 3 (link-pairing estimate). Let γ, γ′ be terms of level j over the same (c, s, c′), with s agreeing and satisfying the fixing condition with norm at least X. Both links have dimension k + 1. Let L = link γ ∩ link γ′, i = k + 1 − dim L, and let T° be the common link (the X₀-projection of the part of L killed by the z-pairing). Put x′ = X if j = ϱ+1 and i = 0, and x′ = 1 otherwise.\n(a) Bases. Choose a basis m of the part of L killed by the z-pairing; its Q₁-Gram matrix is the Gram matrix of its X₀-projection, whose columns span T°. Extend m, Q₁-orthogonally, to a basis (m | u) of L and then to a basis (m | u | y) of link γ, with y (i columns) independent modulo L.\n(b) Leading minor versus discriminant. By the lifting lemma, the basis (m | u | y) of link γ has integral lifts at c whose squared link discriminant, times (i_j(κ)·i_j(κ⁻¹)·𝔡(κ))², is at most Δ_j(γ)² (κ the position of γ, i_j the row index, 𝔡 the saturation index). Because the three blocks are Q₁-orthogonal, the lifts can be split so that the squared link discriminants multiply: d(m)·d(u)·d(y) equals that of the whole basis. Now apply the leading-minor inequality to u, whose r columns lie in link γ and are independent modulo X₀². Pair u with the vector of link γ (and of link γ⁻¹) realising 𝗀(γ) = D_j·D̄_j·(1 − yȳ). The resulting pairing matrix is N times a 2 × 2 block of rank ≤ 2, and at levels j ≤ ϱ the second row is unavailable; this gives r ≤ 1 + (j−ϱ)₊. The determinant of the pairing is a nonzero element of E whose lifted version is integral, so the Liouville inequality for Gram determinants gives (x′·Δ_j(γ))² ≤ d(u)·max(∏_v|𝗀(γ)|_v, N^f·Δ_j(γ))².\n(c) The factor X. When j = ϱ+1 and i = 0 (so L = link γ and r = 2), the integral lifts of the two pairing vectors give an integral matrix vanishing on X and κX. The determinant of their pairings with z and κz is a finite idele. Since s agrees and fixes vectors modulo chosen primes of total norm at least X, agreeing characters force shared vectors up the flag, and the index of this determinant is at least X. This is the factor x′ = X in (b); otherwise the index is ≥ 1.\n(d) Assembling. Since dim L = dim T° + r and r ≤ 1 + (j−ϱ)₊, we get k ≤ dim T° + i + (j−ϱ)₊, and i = 0 forces link γ = link γ′. The sublattice index inequality applied to the lifted m-block gives (disc(L_c ∩ T°)·o)² ≤ d(m), with disc(L_c ∩ T°) > 0 and frame-value index o ≥ 1. (The X-rows of the integral lifts lie in the lattice defining o, by the identity of frame Gram matrices under conjugation by class coordinates.) Combining with (b), and using G(γ) = max(∏_v|𝗀(γ)|_v, N^f·Δ_j(γ))/(i_j(κ)i_j(κ⁻¹)), gives (P(γ,γ′)·x′)²·d(y) ≤ G(γ)², where d(y) is the squared link discriminant of the lifted complement y.\n(e) Both orders. Apply (a)–(d) to (γ, γ′) and to (γ′, γ). Both links have dimension k + 1, so the codimension i is the same, giving complements y ⊂ link γ and y′ ⊂ link γ′. The matrix y*·(g⁻¹·link form)·Q·y′ is nonsingular: a combination of y orthogonal to y′ would lie in L, against the choice of y. Here Q is the diagonal matrix with Q*·(link form)·Q = 4·Q₁. On the lifts it is integral, because the positions of γ and γ′ have the same reduction s, so one position times the inverse of the other lies in the principal level. The Liouville inequality then gives d(y)·d(y′) ≥ (g/2)^{4if}. Multiplying the two inequalities of (d) and taking square roots gives P(γ,γ′)·P(γ′,γ)·x′² ≤ (2/g)^{2if}·G(γ)·G(γ′).\n\nStep 4 (one pair). Fix a pair as in Step 2: γ, γ′ ∈ T over the same (c, s, c′), s ∈ Ω agreeing, both near class representatives of level j, not with link γ = link γ′ ∈ R. Take i and x′ as in Step 3.\n(4a) Numerical inequality: τ⁴·D_j·(2τ²)^{(j−ϱ)₊}·κ_cod^i / x′^k ≤ C/τ³.\n- Case j = ϱ+1, i = 0: link γ = link γ′ ∉ R, so (iii) gives τ¹²𝖽/X^k ≤ C, which dominates 2τ⁹𝖽/X^k.\n- Case j = ϱ+1, i ≥ 1: κ_cod ≤ 1, and admissibility gives τ¹⁸·κ_cod·𝖽 ≤ 𝖽₁ ≤ C, which dominates 2τ⁹·κ_cod·𝖽.\n- Case j = 0: the left side is at most τ²⁰𝖽₁; γ has level 0, so it is in normal form from index 0 and (ii) applies.\n- Case 1 ≤ j ≤ ϱ: the left side is at most τ^{20−32j}𝖽₁ ≤ 𝖽₁ ≤ C by (i).\n(4b) Matching factors. By definition (cs(G(γ))·cs(G(γ′)))² = τ⁸·D_j²/(M₀²·g^{4·min(ϱ,j)·kf}·(G(γ)G(γ′))^{k+1}), with M₀ = |S̄|·#{classes}·N^{−kf}. On the other side, pw(γ,γ′)·pw(γ′,γ) is the product of:\n- the factors M_{codim T°}^{−1} = (M₀(2τ²)^{codim T°})^{−1};\n- the lattice discriminants of the common links to the power −(k+1);\n- the index [Ô : gÔ] to the power −k·min(j,ϱ), which equals g^{−2kf·min(j,ϱ)} by the index of g times the integral vectors;\n- the frame-value and saturation indices to the power −k.\nThe pair-invariant inequality of Step 3(e) bounds the product of these discriminants and indices by G(γ)G(γ′)·(2/g)^{2if}/x′². The bound (P·x′)²·d(y) ≤ G² of Step 3(d) and codim T° ≤ i + (j−ϱ)₊ absorb the remaining powers, with the powers of b/g and 2τ² collected into κ_cod^i and (2τ²)^{(j−ϱ)₊}. By (4a), (cs(G(γ))·cs(G(γ′)))² ≤ (C/τ³)²·pw(γ,γ′)·pw(γ′,γ). Since ab ≤ (a+b)², cs(G(γ))·cs(G(γ′)) ≤ (C/τ³)·(pw(γ,γ′) + pw(γ′,γ)).\n\nStep 5 (summing). The pair weight vanishes unless the two terms are congruent near class representatives of level j. Summing Step 4 over all c, c′, γ, γ′ bounds the off-diagonal part by ν²·(C/τ³)·2·Σ pw ≤ ν²·(C/τ³)·2·2τ² = 4ν²C/τ, by the total pair-weight bound.\n\nStep 6 (comparison). With e = ϱ + 1 − j + 31 ≤ 10⁵n⁹f one has b^e ≤ τ. Since b ≥ 4, 4·b³⁰·4^{ϱ+1−j} ≤ b^e ≤ τ, so 4C/τ ≤ C/(b³⁰·4^{ϱ+1−j}). Dividing by ν² gives the bound w + C/(b³⁰·4^{ϱ+1−j})."
}