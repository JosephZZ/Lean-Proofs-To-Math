Below is the paper of a PARENT section of a long mathematical paper, and the title and statement of a result proved in one of its SUBSECTIONS. The parent cites the subsection's result as an already-proved theorem (under some label, e.g. "Theorem 5.2", "Theorem T", "the One-Square Theorem", or by description).

Find where the parent paper USES this result in its argument — not merely where it is stated or listed among "results used". Return JSON only:
{"label": "<how the parent refers to the result, or null>",
 "stated_at": "<section/heading where the parent states or lists it, or null>",
 "uses": [{"where": "<section heading / step name>", "quote": "<VERBATIM text of the parent at the citation, 15–60 words, copied exactly, no ellipses inside>", "purpose": "<one line: what this step uses the result for>"}],
 "found": true|false}
Give 1–3 uses, most important first. If the parent never uses it explicitly, return "found": false and "uses": [] (do not guess).

