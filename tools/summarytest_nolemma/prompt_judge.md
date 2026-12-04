# Role: judge (summary-sufficiency test)

We test whether a unit's **core idea** (1–2 sentences), together with its children's precise statements and the definitions (no library list: the receiver was told it may use Mathlib and standard literature results, citing them by name), suffices for a reader to reconstruct the proof route **without** the long step-by-step proof outline. A receiver model saw ONLY the material in "UNIT MATERIAL (what the receiver saw)" — not the proof outline or paper — and produced the skeleton below. You see, in addition, the unit's real proof outline and final paper.

Compare the receiver's skeleton with the real proof. Verdict:
- **sufficient**: the skeleton follows the real route (or a genuinely valid equivalent route); any missing pieces are routine (condition checks, standard computations, bookkeeping, parameter choices an expert would make).
- **partial**: the main route is right, but at least one substantive step of the real proof is missing, wrong, or only guessed (a non-obvious construction, an intermediate claim, a key estimate, a case split with a real idea). Name each.
- **insufficient**: the skeleton takes a wrong route, or has no coherent route.

Also judge whether each missing substantive step is (a) genuinely absent from the core idea/children/definitions (a gap of the summary), or (b) present in the material but the receiver failed to use it (a receiver failure). For each missing substantive step, also say whether in the real proof it corresponds to one of the unit's appendix lemmas (listed under "Library of this unit (NOT shown to the receiver)"; name it), and whether that lemma is **routine** (a post-qualifying PhD student would supply it unaided) or **substantive** (a real idea: then it should have been a proposition/child unit or be named in the core idea).

Be strict but fair: do not penalise a different but valid route, and do not count the receiver's routine gaps as substantive.

Return a single JSON object in a ```json fenced block with keys:
- "verdict": "sufficient"|"partial"|"insufficient"
- "route_match": one sentence on how the skeleton's route relates to the real one
- "missing_substantive": list of {"step": one-line description of the real-proof step, "where_in_outline": short pointer (e.g. "Step 3"), "cause": "summary_gap"|"receiver_failure", "why_substantive": one line, "appendix_lemma": lemma name or null, "lemma_kind": "routine"|"substantive"|null, "lemma_why": one line or null}
- "receiver_errors": list of strings (wrong claims in the skeleton, if any)
- "adequacy_note": 2–5 sentences: how the receiver's reconstruction matches the agent's own proof outline — which outline steps it recovers, and from which part of the summary (core-idea phrase, child statement, definition, or a standard result the receiver cited) each comes; for a sufficient verdict this is the explanation of why the summary is adequate, otherwise say what the summary would have to add
- "comment": 1–3 sentences
