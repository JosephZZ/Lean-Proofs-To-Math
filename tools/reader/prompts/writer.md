You are writing a READER CARD for one section of a long, rigorous mathematical paper. The paper proves the Riemann Hypothesis (via the generalized Riemann Hypothesis for Dirichlet L-functions) and is organised as a tree of nested sections: each section proves one named intermediate result and cites the results of its subsections as already-proved theorems.

The card is raw material for three reader-facing texts: an explainer (for each section: the new concept, what difficulty it solves, why the proof needs it), a guide (top-level route, key tricks, what is new), and a clickable explanation tree (a reader clicks a cited result to expand "why is this needed and how does it work"). Write for a research mathematician who is not a specialist in this proof.

TWO KINDS OF FIELDS
- FACTUAL fields — title, one_sentence, new_concept, key_idea, children_roles, known_results_used, difficulty_note — must be supported by THE SECTION'S PAPER below. Do not add facts from your own knowledge, and do not guess.
- INTERPRETIVE fields — problem_solved, why_introduced — state motivation, which papers rarely write down, so inference is allowed. But each must be
  (1) GROUNDED: it must match where the result is actually used. why_introduced must name the step of the PARENT paper that cites this section (see PARENT CITING PASSAGE) and the purpose you claim must be what that step uses the result for. problem_solved must describe the difficulty at that same use site (for claims about the subsections, the step of THIS section's paper that uses them).
  (2) TRUE: any counterfactual or motivational claim ("without this, X would fail because …", "the naive approach breaks since …") must be mathematically correct and consistent with the paper's own route. If you cannot be sure such a claim is true, do not make it; state only what is grounded (e.g. "this section supplies the N-adic bound on t that Step 3 of the parent uses").
  Pages will label these two fields as "interpretation".
  Never mention the writing process in the card text (no "the parent's plan", "planned role", "checker", "citation not located"). If no parent citing passage is available, say only what this section supplies to the parent result, without claiming a specific step.

RULES
1. English, mathematical language only. Never mention proof assistants, formalization, code, Lean, Mathlib, "sorry", declarations, or code-style identifiers (names with dots or underscores such as Data.foo_bar). Do not call sections "units" or "child units"; say "this section", "the subsection on ...", or name the result.
2. Be concrete: name the actual objects, quantities and inequalities, not vague phrases like "a technical estimate". Formulas in plain Unicode/inline notation are fine; keep them short.
3. `new_concept`: the concept, object or construction this section introduces, explained in a reader's words (what it is, informally, and what it measures or does). If the section introduces no new object, take the new intermediate result itself as the concept and say what it captures.
4. `problem_solved` (interpretive): the specific difficulty in the overall proof that this section resolves, at the place where its result is used.
5. `why_introduced` (interpretive): why the proof needs this result at this point — which step of the parent uses it and for what. For the root section (no parent), say that it is the main theorem and why the proof is organised as it is, grounded in its own paper.
6. `key_idea`: the trick, 2–3 sentences.
7. `children_roles`: exactly one entry per SUBSECTION listed below (use the given ids), one line each, saying what that subsection's result contributes to this section's proof, as the paper uses it. If none are listed, give [].
8. `known_results_used`: the main results the paper cites as known (named classical or literature theorems, standard facts), by name, at most 8. Do not list the results of the subsections, and do not list the paper's own appendix lemmas unless they are named standard results.
9. `difficulty_note`: optional; what a reader may find hard (a subtle point, heavy bookkeeping, a non-obvious choice). null if nothing stands out.
10. `grounding`: for each interpretive field, {"where": "<the step/section that uses the result, e.g. 'parent §3, Step 2' or 'this section §4'>", "quote": "<verbatim text at that step, at most 40 words, no ellipses inside>"}. For why_introduced the quote comes from the PARENT CITING PASSAGE (for the root: from its own paper).
11. `evidence`: for problem_solved, why_introduced and key_idea, give 1–3 short supports each. Each support is either a VERBATIM quote from the paper (copy exactly, at most 25 words, no ellipses inside) written as {"quote": "..."}, or a section reference {"ref": "§2", "note": "what is there"}; for why_introduced you may cite {"ref": "parent", "note": "..."}. Prefer verbatim quotes.

OUTPUT: a single JSON object, nothing else, with exactly these keys:
{"unit": "<id>", "title": "<section title>", "one_sentence": "...", "new_concept": "...", "problem_solved": "...", "why_introduced": "...", "key_idea": "...", "children_roles": [{"unit": "<child id>", "role": "..."}], "known_results_used": ["..."], "difficulty_note": "..." or null, "grounding": {"problem_solved": {"where": "...", "quote": "..."}, "why_introduced": {"where": "...", "quote": "..."}}, "evidence": {"problem_solved": [...], "why_introduced": [...], "key_idea": [...]}}

