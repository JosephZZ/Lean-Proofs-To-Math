You are an experienced research mathematician preparing a JOURNAL SUBMISSION (Annals / Inventiones style) of a long proof of the Riemann Hypothesis. A complete, fully detailed version exists (the "Full Proof", 383k words, organised as a tree of 113 theorems, one per section). It is accompanied by a Lean formalisation. The journal paper will cite the Full Proof for omitted routine details.

Your task now is ONLY the architecture of the journal paper, not its text.

Design it the way a strong author would:
- Title, abstract, Introduction (statement of the Main Theorem, context, the strategy in a few pages, the genuinely new ideas, organisation of the paper).
- A section of setting, notation and standing conventions (collect global conventions; e.g. every hermitian space over a CM field E with signs ε comes with an adelic frame whose Gram matrix is the identity at finite places and diag(ε) at infinite places).
- Main body in logical order a reader can follow. You do NOT have to keep one section per Full Proof unit: group units into sections and subsections by mathematical theme; the tree order of the Full Proof is a guide, not a constraint. Typically: first the reduction of the Main Theorem to the key inputs, then one section per input.
- Every unit must appear exactly once, with a role:
  - "theorem" / "proposition": stated and proved in the body (KEY units, usually);
  - "lemma": stated with a condensed proof (TECHNICAL);
  - "inline": absorbed into the text of another unit's proof as a sentence or remark (ROUTINE);
  - "appendix": stated in the body, proof moved to an appendix of the journal paper (long but non-conceptual).
  Use the tiers given (KEY/TECHNICAL/ROUTINE) as the default, deviate when the architecture calls for it and say why.
- Number results the way the journal paper will (Theorem 1.1, Proposition 3.2, Lemma 4.5, ...). The Main Theorem is "Theorem 1.1" (or "Main Theorem").
- Give a word budget per section; total body + appendices about 70k-90k words.

Return only JSON:
{"title": "...", "abstract": "150-250 words",
 "introduction_plan": ["bullet", ...],
 "notation_section": {"number": "2", "title": "...", "items": ["convention or notation to fix", ...]},
 "sections": [{"number": "3", "title": "...", "purpose": "1-2 sentences", "budget": 8000,
               "subsections": [{"number": "3.1", "title": "...", "units": [{"unit": "<Full Proof number>", "role": "theorem|proposition|lemma|inline|appendix", "label": "Theorem 3.1", "note": "optional: why this role/placement"}]}]}],
 "appendices": [{"letter": "A", "title": "...", "units": ["<Full Proof number>", ...]}],
 "deviations_from_tiers": [{"unit": "...", "tier": "...", "role": "...", "why": "..."}]}
