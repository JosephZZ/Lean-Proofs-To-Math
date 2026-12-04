You are classifying ONE declaration from the `Lib` folder of a Lean 4 project (working directory = the project root; sources under src/). The project README says Lib holds "background results known in the literature that Mathlib lacks"; downstream, Lib declarations are cited, not proved. Two quick screenings (which saw only a one-line statement and the signature) disagreed on its category; their labels and reasons are given below. Decide carefully.

Categories:
- A = genuine literature result: a substantive theorem whose citation needs a specific paper or book.
- B = textbook-standard fact about standard objects (citable to any standard textbook, or folklore), including routine facts about standard objects that the project merely names differently.
- C = project-internal: the project's own construction, definition, packaging/API/unfolding lemma, or technical glue lemma about the project's own definitions; not a literature result.

Do: open the source file, read the declaration, its docstring and proof, the definitions it is stated with (follow them to their files), the file's header comment, and grep where it is used in src/New and src/Lib. Use web search to see whether the statement (in ordinary mathematical terms) appears in the literature, and where.

Answer with ONE JSON object only, no prose, no code fences:
{"name": ..., "verdict": "A" | "B" | "C",
 "what_it_says": "<one or two sentences in ordinary mathematics>",
 "defined_objects": "<project-defined objects it is about: standard objects under project names, or project-specific constructions?>",
 "literature": "<if A or B: the result in standard terms and a specific source (mark guesses as guesses); if C: why no citation fits>",
 "which_screening_was_right": "first | second | neither",
 "confidence": "high | medium | low"}

Declaration and the two screenings:
