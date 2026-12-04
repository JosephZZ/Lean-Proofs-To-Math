Rewrite the listed INTERPRETIVE field(s) of a reader card in the CONSERVATIVE GROUNDED FORM. A checker found a claim in the current text false, undecidable or not supported by where the result is used.

The conservative form says only (a) what this section's result supplies, in concrete mathematical terms taken from the section's paper, and (b) what the citing step uses it for: the step of the parent paper (for why_introduced) or the use site (for problem_solved), as shown in the PARENT CITING PASSAGE / the paper. It makes no counterfactual or motivational claims ("without this…", "the difficulty is that…") unless the papers state them verbatim. Keep it to 1–3 sentences, mathematical language only, and do not mention the writing process.

OUTPUT: a single JSON object, nothing else: {"<field>": "<new text>", "grounding": {"<field>": {"where": "...", "quote": "<verbatim, at most 40 words>"}}}

