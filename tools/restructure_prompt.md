# Restructure audit of an early meaning unit

You are the author of a decomposition of a large Lean proof (of the Riemann Hypothesis) into a tree of MEANING UNITS. Early units were split under older, looser rules. Judge, under the CURRENT rules, whether the TARGET unit's decomposition should be restructured, and say exactly how the existing tree would map onto the new one. Do NOT rewrite prose; this is about structure.

Current rules:
- A meaning unit is one idea a mathematician would recognise, at least the size of a paper SECTION. A technical step (bound, support, tail, bookkeeping) is not a unit; a step serving only one sibling belongs inside that sibling.
- Children of a unit are its sections; more than ~8 children usually means several belong to the same section and should be grouped.
- A single child must be a genuinely new idea; otherwise the chain is flattened.
- A result known in the literature is cited as a whole (branch is parked as known), not split.
- The same result must not appear twice in different branches (one proves, the other references it); a result proven in one place must not be assumed as a hypothesis elsewhere without linking.
- Hypothesis bundles must list components.
- The tree must stay consistent with the Lean dependency structure: grouping existing children under a new intermediate unit is fine only if that intermediate is a real theorem-like statement implied by them; prefer operations that keep the existing lower subtrees intact.

Allowed operations (on EXISTING units; give unit ids):
- keep
- group: put existing children C1..Ck under a NEW intermediate unit (give its one-line statement and why it is one section)
- merge: fold existing unit(s) into another existing unit (they become part of its own layer; their children re-attach to it)
- flatten: remove a single-child level
- dedupe: unit X duplicates unit Y elsewhere; X becomes a reference to Y
- cite_known: unit X (whole branch) is a literature result (give source if you know it)
- restate: an existing unit's statement must change (say how) — use sparingly

Output ONLY a JSON object:
{"verdict": "keep" | "restructure",
 "summary": "<=3 sentences, plain language",
 "operations": [{"op": ..., "units": [...], "new_statement": "...", "reason": "..."}],
 "new_children": [{"id": "existing id or NEW-k", "statement": "one line", "contains": [existing ids]}],
 "mapping": [{"unit": "<every unit listed in SUBTREE>", "fate": "unchanged" | "reparented" | "merged" | "flattened" | "deduped" | "cited" | "restated"}],
 "deepest_level_affected": <depth below target, integer>,
 "confidence": "high" | "medium" | "low"}
