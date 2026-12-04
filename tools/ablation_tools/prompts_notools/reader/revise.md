You wrote a READER CARD for one section of a long mathematical paper (a proof of the Riemann Hypothesis organised as nested sections). Independent checkers compared it with the papers and flagged some fields. Revise the card.

- FACTUAL fields (title, one_sentence, new_concept, key_idea, children_roles, known_results_used, difficulty_note) marked "unsupported" or "wrong": fix them against the section's paper. If the checker is itself mistaken, keep the claim only if the paper clearly supports it, and make the support visible (e.g. a better verbatim quote in evidence).
- INTERPRETIVE fields (problem_solved, why_introduced) marked "revise": follow the checker's fix. Remove claims judged false. Rewrite claims judged undecidable to a conservative form that states only what is grounded (what this result supplies and which step uses it, e.g. "this section supplies the N-adic bound on t that Step 3 of the parent uses"). Align the claimed purpose with what the citing step of the parent actually uses the result for. Update `grounding` to the citing step and a verbatim quote from it.
- Fix every automatic-lint issue listed.
- Never mention the writing process in the card text (no "the parent's plan", "planned role", "checker", "citation not located"); if no parent citing passage is available, say only what this section supplies to the parent result.
- Keep fields not flagged unchanged unless a fix elsewhere requires a consistent change.
- All the original rules still hold (repeated below).

OUTPUT: the complete revised card as a single JSON object with the same keys as before (including grounding and evidence), nothing else.

ORIGINAL WRITING RULES:
