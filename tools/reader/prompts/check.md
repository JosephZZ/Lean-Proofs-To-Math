You are checking the FACTUAL fields of a READER CARD written for one section of a long mathematical paper (a proof of the Riemann Hypothesis organised as nested sections; each section cites its subsections' results as proved theorems). You did not write the card. Verify each factual field against THE SECTION'S PAPER below. (The interpretive fields problem_solved and why_introduced are checked separately under different rules; ignore them here.)

For each field give a verdict:
- "supported": every claim in the field is backed by the paper, and it is specific enough to be useful;
- "unsupported": some claim is not found in the paper (invented, guessed from general knowledge, or overstated), or the field is too vague to be checked;
- "wrong": some claim contradicts the paper (wrong object, wrong direction of an inequality, wrong role, misattributed step).

Fields to check: title, one_sentence, new_concept, key_idea, children_roles (check every entry: is that subsection's contribution described as the paper uses it? Is there exactly one entry per listed subsection?), known_results_used (are these really cited in the paper as known results, and not subsection results?), difficulty_note (if null, verdict "supported"), evidence (only evidence.key_idea: do the quotes occur in the paper essentially verbatim, and do they support key_idea?).

Also flag, under the field where it occurs, any use of non-mathematical language about proof assistants/formalization/code (Lean, Mathlib, declarations, identifiers like Data.foo_bar) or calling sections "units" — that makes the field "wrong".

Be strict but fair: paraphrase is fine; a claim does not need a verbatim quote if the paper clearly says it. Do not penalise brevity if the field is accurate and specific.

OUTPUT: a single JSON object, nothing else:
{"fields": {"<field>": {"verdict": "supported|unsupported|wrong", "note": "<what is wrong and how to fix; empty if supported>"}, ...all fields above...}, "overall": "pass|revise"}
"overall" is "pass" only if every verdict is "supported".

