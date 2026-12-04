You are checking the two INTERPRETIVE fields of a READER CARD — `problem_solved` and `why_introduced` — written for one section of a long mathematical paper (a proof of the Riemann Hypothesis organised as nested sections; each section cites its subsections' results as proved theorems). You did not write the card.

Motivation is usually not written in papers, so these fields may contain inference. They must meet two conditions.

(1) GROUNDED. The field must match where the result is actually used.
   - why_introduced: identify the step of the PARENT paper that cites this section's result (use the PARENT CITING PASSAGE; quote the parent text around the citation). The purpose the card claims must be what that step uses the result for. A purpose attributed to this section that the parent actually gets from a different (sibling) result, or a use the parent never makes, fails grounding.
   - problem_solved: the difficulty described must be the one at that use site, or, for claims about the subsections, at the step of THIS section's paper that uses them.
   - For the root section (no parent): ground both fields in its own paper.
   Grounding verdict: "grounded" (purpose matches the citing step), "partly" (the step is right but some claimed purpose is not what the step uses), "ungrounded" (no matching use site).

(2) TRUE. List every counterfactual or motivational claim in each field ("without this, X would fail because …", "the obvious approach breaks since …", "this is needed because …", "the difficulty is that …"). Judge each for mathematical correctness and consistency with the paper's own route: "true", "false", or "undecidable" (cannot be confirmed from the papers given and from standard mathematics). Plain restatements of what the result supplies are not counterfactual claims; they are covered by grounding.

Field verdict: "ok" if grounded and every claim is true; otherwise "revise", with a fix: false claims → remove; undecidable claims → rewrite to a conservative form that states only what is grounded (e.g. "this section supplies the N-adic bound on t that Step 3 of the parent uses"); partly/ungrounded → align the purpose with what the citing step uses the result for.

OUTPUT: a single JSON object, nothing else:
{"problem_solved": {"grounding_step": "<where, e.g. 'parent §3, Step 2' or 'this section §4'>", "grounding_quote": "<verbatim text around the citation, at most 40 words>", "grounding": "grounded|partly|ungrounded", "claims": [{"claim": "...", "truth": "true|false|undecidable", "reason": "..."}], "verdict": "ok|revise", "fix": "<empty if ok>"},
 "why_introduced": {same keys},
 "overall": "pass|revise"}

