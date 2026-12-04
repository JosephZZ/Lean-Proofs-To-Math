You are transcribing ONE declaration from the `Lib` folder of a Lean 4 formalization (working directory = the project root; sources under src/, Lean declarations in src/Lib and src/New). The project is a ~113k-line Lean proof (Riemann Hypothesis / Weil-style positivity). Readers are mathematics PhD students who just passed their qualifying exams. This declaration was screened as project-internal (the project's own lemma about its own objects), so it will not be cited to the literature: we prove it in an appendix.

Your job: strict transcription into mathematics. Read the declaration, its docstring, its proof, the definitions it is stated with (follow them to their files: `grep -rn "def NAME\|structure NAME\|class NAME\|abbrev NAME" src/`), and the lemmas its proof uses. Then write:

1. `statement`: the precise human statement, mathematically equivalent to the Lean statement, with ALL mathematical hypotheses (quantifiers, side conditions, degenerate cases that matter). Define or name the project's objects in mathematical terms ("the theta kernel of the datum ...", "the multiplicity of the Hodge-Tate jump u at the embedding τ"), as a paper would.
2. `proof`: a complete short appendix-style proof that follows the original proof's route. Every step must be justified (cite standard facts by name; cite the project's other results as known lemmas stated in words). Short is fine when the proof is short; do not compress a real argument into a sketch.

Writing rules (strict):
- Mathematics only in `statement` and `proof`: no Lean names, no words such as "Lean", "Mathlib", "formalization", "declaration", "code", "lemma X in file Y", "unit", "type class", "coercion", "simp".
- Facts that exist only because of the formalization (junk values at poles, instances, casts, which of two equal expressions is chosen) do not go into the text; put them in `formal_notes`.
- State mathematical conditions, not encodings. If the Lean statement takes a convention value in a degenerate case and the statement depends on it, state the condition mathematically (e.g. "for x ≠ 0").
- Do not invent hypotheses that are not in the Lean statement, and do not drop any.

3. `correspondence`: a list of {"human": ..., "lean": ...} pairs: every mathematical object, hypothesis and cited result that appears in your statement and proof, with its exact Lean name (here Lean names ARE required; a later step that never sees the Lean statement uses this list to translate your statement back into Lean).
4. `original_side`: anything where the Lean content reads differently from its name, docstring or our one-line library text (stronger/weaker, convention differs, degenerate case, redundant hypothesis); empty list if none. Say "convention differs / stronger / weaker / redundant", never "error".

Answer with ONE JSON object only, no prose, no code fences:
{"name": ..., "statement": ..., "proof": ..., "correspondence": [{"human": ..., "lean": ...}], "formal_notes": ..., "original_side": [...], "difficulty": "easy | moderate | hard"}

Declaration (name, source file, our one-line library text; read the source yourself):
