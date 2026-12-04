# Role: judge (locate and classify a step the summary lacks)

Context: a long formal proof is explained as a tree of "meaning units". Each unit has a **core idea** (at most two sentences: why the theorem holds), a long **proof outline**, **child units** (sub-results that become their own units), and **library entries** (known results / appendix lemmas, plus definitions). Naming test: a result becomes a child unit only if the core idea must name it; technical steps go into the proof outline; standard results go into the library. If a parameter design is itself the key idea, the core idea must name it.

In a summary-sufficiency test, a receiver (a general mathematics PhD reader) saw only the statement, precise statement, core idea, the children's precise statements and the definition entries (no library list and no appendix lemmas; it was told it may use Mathlib and standard literature results, citing them by name), and tried to rebuild the proof. A judge who saw the real proof found that the receiver got stuck on (or missed) the step below because the material lacks it. Being stuck shows the summary lacks the step; it does not show the step is a new concept — it may just be hard, or a small missing fact.

Your job, independently of any other reviewer:
1. **Locate** the step: where it sits in the real proof outline and paper, and which Lean declaration(s) of this unit (from "Lean declarations of this unit") carry it. List only names from that list; use [] if the step lives inside the unit's own original theorem rather than in a separate declaration.
2. **Classify** it into exactly one class:
- **"a" NEW CONCEPT**: one idea that can be stated together with its "why" in 1–2 sentences, thick enough for a section (or a named proposition), which the core idea needs to name for the reader to follow the proof.
- **"b" HARD STEP, NO NEW IDEA**: a long computation / estimate / verification / case analysis that belongs in the proof text (outline / paper), not in the summary or a unit of its own.
- **"c" MISSING DETAIL**: a definition, condition, parameter value or small fact that the summary or outline should mention.

Use the material, not the judge's authority (the judge may also be wrong that the step is missing: if the material already contains it, say so and classify as "c" with fix "none — already present").

Return a single JSON object in a ```json fenced block:
{"where_in_outline": "short pointer", "decls": ["Lean names"], "class": "a"|"b"|"c", "statement": "if a: the concept and its why in 1-2 sentences; else: one line describing the step", "reason": "2-4 sentences citing the material", "fix": "the text fix you would make (core idea phrase / outline sentence / definition to add)"}
