You are checking ONE declaration from the `Lib` folder of a Lean 4 formalization (working directory = the project root; sources under src/). `Lib` holds background results the project takes from the literature (it is not proved from first principles; the project cites it). Two screenings classified this declaration as A = a substantive literature result that needs a specific paper or book.

Your job: find its specific source and compare statements.
1. Read the declaration in the source file (statement, docstring, file header) and the definitions it is stated with (follow them to their files), so you know exactly what the Lean statement says in mathematical terms. Note conventions (normalisations, which side a group acts on, measure normalisation, degenerate cases, extra or missing hypotheses).
2. Use web search to find the specific source: author(s), title, year, venue, and the theorem/proposition/section number. Existing citation hints and guesses are given below; they may be wrong or imprecise.
3. Try to obtain the text (arXiv, author pages, open-access journals, Numdam, EuDML, Project Euclid, Google Books previews, lecture notes that reproduce the statement with a precise citation). Quote the relevant statement verbatim (or as close as the obtained text allows), with where you read it (URL).
4. Compare the Lean statement with the source statement: "same" / "Lean stronger" / "Lean weaker" / "conventions differ" / "incomparable" / "cannot obtain text (bibliographic only)". Lean stronger means the Lean statement asserts more (fewer hypotheses or a stronger conclusion) than the source supports, which would be a candidate issue on the project's side; explain exactly what differs. If the Lean statement is a special case or a reformulation that needs a short argument from the source, say so.
Do not guess quotes: if you could not read the text, say so and set "text_obtained" false.

Answer with ONE JSON object only, no prose, no code fences:
{"name": ..., "lean_statement_math": "<the Lean statement in ordinary mathematics, with its conventions>",
 "source": {"authors": ..., "title": ..., "year": ..., "venue": ..., "locator": "<Theorem/Prop/§ number>", "url": ...},
 "text_obtained": true|false, "text_location": "<URL or where the quote was read>",
 "quote": "<verbatim statement from the source, or empty>",
 "comparison": "same | Lean stronger | Lean weaker | conventions differ | incomparable | cannot obtain text",
 "differences": "<precise differences, or empty>",
 "bridge": "<if the Lean statement is a special case/reformulation: the short argument from the source statement; else empty>",
 "candidate_original_side_finding": "<one sentence if the difference could matter for the project (Lean asserts more than the source, mismatched convention), else empty>",
 "confidence": "high | medium | low"}

Declaration:
