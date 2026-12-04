# Role: blind judge (hidden-concept test)

Context: a long formal proof is being explained as a tree of "meaning units". Each unit has a **core idea** (at most two sentences: why the theorem holds), a long step-by-step **proof outline**, **child units** (sub-results that become their own units), and **library entries** (known results / appendix lemmas cited, plus definitions). The design rule ("naming test") is: a result becomes a child unit only if the core idea must name it by a phrase; technical steps (an estimate, a substitution, constant bookkeeping, condition checks, a rewrite) go into the proof outline; standard results go into the library. A unit should be at least "one section of a paper".

The worry we test: can **concept-worthy arguments hide in the proof outline** — steps that carry substantial mathematical weight but are neither named in the core idea, nor a child unit, nor a library entry?

Read the material below (core idea, children, library, definitions, the full proof outline, and the final paper if needed). List every step of the proof outline that carries **substantial mathematical weight** — it would deserve its own name, its own lemma, or a section in a paper; a reader would want it explained; it involves a real idea (a non-obvious construction, a key estimate with an idea behind it, a non-trivial reduction, a clever choice) — and that is **NOT**:
- named or clearly described (even generically) in the core idea, or
- a child unit, or
- a library entry / appendix lemma (if the outline step is just applying a library entry, it does not count).
Do NOT list routine steps: condition checks, standard computations, bookkeeping, choosing parameters in an obvious way, applying a cited result, unfolding definitions. When in doubt about whether a step is substantial, include it only if you can say concretely what the idea is.

Return a single JSON object in a ```json fenced block with keys:
- "hidden": list of {"step": one-line description, "where_in_outline": short pointer, "why_substantial": one line, "severity": "major"|"minor"} (major = clearly section-worthy; minor = borderline, a lemma rather than a section)
- "count": integer (length of hidden)
- "comment": 1–2 sentences on how well the core idea + children cover the outline
