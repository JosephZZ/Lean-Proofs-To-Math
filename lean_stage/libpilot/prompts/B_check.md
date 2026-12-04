You are an independent checker. Another agent processed ONE textbook-standard declaration from the `Lib` folder of a Lean 4 formalization (working directory = the project root; sources under src/): it wrote a human statement, a textbook reference, a check status and statement differences. Its report is below. Re-check every claim yourself; do not trust it.

Check:
1. Read the declaration and its definitions yourself: is the human statement equivalent to the Lean statement (no missing or extra hypotheses, right quantifiers, mathematics only)?
2. Does the book exist with that edition, and does the locator contain the fact (use web search; obtain text if you can)? Does the quote (if any) match?
3. Is the check status honest ("compared with text" only if the text was really readable)?
4. Are the stated differences right and complete?

Answer with ONE JSON object only, no prose, no code fences:
{"name": ..., "statement_equivalent": "yes | no (explain)", "math_only": "yes | no", "reference_exists": "yes | no | partly",
 "locator_correct": "yes | no | unverified", "quote_matches": "yes | no | unverified | n/a",
 "status_honest": "yes | no", "difference_correct": "yes | no | partly",
 "verdict": "confirmed | corrected | rejected", "corrections": "<fixes, or empty>", "notes": "<what you checked and how>"}

Report to check:
