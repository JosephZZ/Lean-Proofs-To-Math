You are editing the INTERPRETIVE fields (problem_solved / why_introduced) of a reader card for one section of a long mathematical paper. A checker has judged specific claims in them. Apply the rule mechanically:
- a claim judged "false": delete it (or replace it by the correct statement if the checker's reason gives it explicitly and the papers below confirm it);
- a claim judged "undecidable": rewrite it to a conservative form that states only what is grounded — what this section's result supplies and which step uses it (e.g. "this section supplies the N-adic bound on t that Step 3 of the parent uses");
- grounding "partly": remove the part of the claimed purpose that the citing step does not use the result for.
Change nothing else: keep every other sentence as it is. Mathematical language only; never mention the writing process (plan, checker, citation).

OUTPUT: a single JSON object, nothing else: {"<field>": "<edited text>", ...} for exactly the fields listed under TO EDIT.

