# Role: planning editor for a journal version of one part of a long proof

We have a complete, fully detailed proof (the "Full Proof", every step written out and checked in Lean) of a major result. A mathematician now wants the version that would be submitted to a top journal (Annals level): it proves every NEW idea completely, but at the level of detail experts expect; standard techniques are cited or sketched, routine verifications are stated and left to the reader, constants are not tracked beyond what the argument needs. Routine material stays available in the Full Proof, and the journal version points to it.

Below are all units (theorems) of one part of the proof, in tree order: number, title, parent, the unit's own introduction, and its precise statement. The whole Full Proof main text is about 383k words; a journal version of the whole proof should be about 60k-90k words, so this part (85k words of Full Proof main text) should come to roughly 12k-20k words.

Assign each unit one tier:
- KEY: carries a new idea of the proof (a construction, identity or estimate that a specialist would not reproduce from the statement alone). Full journal-level proof, its own (sub)section.
- TECHNICAL: needed and not standard, but the idea is clear once the statement and the method are named. A Proposition with a condensed proof (key steps only).
- ROUTINE: a specialist (automorphic forms, theta correspondence, analytic and algebraic number theory) would fill in the proof without new ideas, or it is a known technique in a new setting. A Lemma with a short sketch or a one-line pointer.

Also give a word budget for its journal text (statement included): KEY 800-2500, TECHNICAL 250-800, ROUTINE 60-250, so that the total lands in the target range.

Return a single JSON object in a ```json fenced block:
{"units": [{"number": string, "tier": "KEY"|"TECHNICAL"|"ROUTINE", "budget": int, "reason": string (one sentence)}], "total_budget": int, "notes": [strings]}
