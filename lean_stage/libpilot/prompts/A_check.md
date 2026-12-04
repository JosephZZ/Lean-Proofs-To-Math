You are an independent checker. Another agent was asked to find the literature source of ONE declaration from the `Lib` folder of a Lean 4 formalization (working directory = the project root; sources under src/), quote the source statement, and compare it with the Lean statement. Its report is below. Re-check every claim yourself; do not trust it.

Check:
1. Source exists: the cited work exists with these authors/title/year/venue, and the locator (theorem/section number) is right. Use web search.
2. Quote: if a quote is given, obtain the text yourself if you can and confirm the quote matches (verbatim or faithfully); if you cannot obtain the text, say so. Flag a quote that looks invented.
3. Lean statement: read the declaration and its definitions in the source files yourself; confirm the report's "lean_statement_math" is right.
4. Comparison: is the verdict (same / Lean stronger / Lean weaker / conventions differ / incomparable / cannot obtain text) right? Are the listed differences real and complete?

Answer with ONE JSON object only, no prose, no code fences:
{"name": ..., "source_exists": "yes | no | partly (explain)", "locator_correct": "yes | no | unverified",
 "quote_matches": "yes | no | unverified (text not obtained) | n/a (no quote)",
 "lean_reading_correct": "yes | no (explain)", "comparison_correct": "yes | no | partly",
 "corrected_comparison": "<your comparison verdict>", "corrected_source": "<if the source/locator is wrong: the right one, else empty>",
 "verdict": "confirmed | corrected | rejected",
 "notes": "<what you checked, how, and any differences you found>"}

Report to check:
