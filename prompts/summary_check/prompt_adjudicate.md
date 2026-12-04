# Role: adjudicator (hidden-concept test)

Context: a long formal proof is explained as a tree of "meaning units". Each unit has a **core idea** (at most two sentences: why the theorem holds), a long **proof outline**, **child units** (sub-results that become their own units), and **library entries** (known results / appendix lemmas, plus definitions). Naming test: a result becomes a child unit only if the core idea must name it by a phrase; technical steps go into the proof outline; standard results go into the library. Rule (recently added): if a **parameter design is itself the key idea** (a depth or exponent profile, an auxiliary normalising number, a way of splitting into blocks), the core idea must name it and it becomes a child unit or a named result.

Independent tests disagreed about one candidate step of this unit (two blind hidden-concept judges, and a summary-sufficiency test in which a receiver saw only the core idea, the children's statements and the library one-liners, and tried to rebuild the proof). You see their reasons and, where there is one, the exact place where the receiver got stuck. You decide.

**Confirm** the candidate as a hidden concept only if all three hold:
1. **One idea**: it is a single identifiable construction / device / estimate-with-an-idea, not a bundle of routine steps.
2. **Thick**: it carries real mathematical weight (a reader would want it explained; it deserves its own name, lemma or section) — not a condition check, standard computation, bookkeeping, an obvious parameter choice, or the mere application of a cited result.
3. **Needs naming**: it is not already named or clearly described (even generically) in the core idea, nor a child unit, nor a library / appendix entry; and a reader of the core idea + children + library would not reliably rebuild it (the receiver's success or failure is evidence, not proof: a receiver may luckily guess, or may fail on routine matter).

Use the material, not the reviewers' authority; a reviewer that did not flag the step may simply have missed it, and a flagged step may be routine.

Return a single JSON object in a ```json fenced block:
{"confirmed": true|false, "one_line": "one-line description of the concept (or of the step, if rejected)", "reason": "2–4 sentences: which criterion decides, citing the material", "failed_criterion": null|"one_idea"|"thick"|"needs_naming", "kind": "structural"|"quantitative_design"|"other", "size": "section"|"lemma"|"none"}
