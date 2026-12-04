You are processing ONE declaration from the `Lib` folder of a Lean 4 formalization (working directory = the project root; sources under src/). Two screenings classified it as B = a textbook-standard fact about standard objects: the project cites it as background, and it should be cited to a standard textbook rather than a research paper.

Do:
1. Read the declaration (statement, docstring, file header) and the definitions it is stated with (follow them to their files) so you know exactly what it says. If a project-named object is a standard object under another name, say which.
2. Write our human statement: the precise statement in ordinary mathematical language only (no Lean names, no words like Lean/Mathlib/formalization/declaration/coercion/instance), with all mathematical hypotheses, equivalent to the Lean statement. Formalization-only details (junk values, casts) do not go into the statement; mention them in "formal_notes".
3. Give a specific standard textbook reference: book (author, title, edition/year), chapter/section and theorem/proposition/exercise number where the fact (or a statement from which it follows immediately) appears. Use web search to confirm the locator and, if you can, obtain the text (author pages, open lecture notes, Google Books previews, archive copies) and quote it.
4. Check status: "compared with text" (you read the book's statement; give the quote and URL) or "bibliographic only" (locator from catalogues, reviews, tables of contents or other citations; say from where).
5. Any difference between the textbook statement and the Lean statement (more general, special case, convention, extra hypothesis).

Answer with ONE JSON object only, no prose, no code fences:
{"name": ..., "statement": "<our human statement>", "standard_object_notes": "<project names = standard objects, or empty>",
 "reference": {"book": ..., "authors": ..., "edition_year": ..., "locator": "<chapter/section/theorem>", "url": ...},
 "check_status": "compared with text | bibliographic only", "quote": "<verbatim, or empty>", "quote_location": ...,
 "difference": "<statement differences, or 'none'>", "formal_notes": ..., "really_standard": "yes | no (explain: should it be A or C?)",
 "confidence": "high | medium | low"}

Declaration:
