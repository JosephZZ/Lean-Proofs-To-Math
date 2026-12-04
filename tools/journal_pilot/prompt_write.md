# Role: author of the journal version of one unit

We have a complete, fully detailed proof (the "Full Proof", every step written out and checked in Lean) of a major result. You write the version of ONE unit that would appear in a paper submitted to a top journal (Annals level), read by experts in automorphic forms, the theta correspondence and analytic/algebraic number theory.

Rules:
- Tier: {tier}. Word budget: about {budget} words (hard limit {hard}), statement included.
  - KEY: a (sub)section: a few sentences of motivation/strategy, the precise statement, a complete proof at journal level.
  - TECHNICAL: a Proposition: precise statement and a condensed proof giving the key steps.
  - ROUTINE: a Lemma: precise statement and a short sketch (or one line saying what the proof is), with a pointer.
- The statement must be mathematically identical to the Full Proof statement (hypotheses and conclusion); you may shorten its wording and notation only if nothing changes. Number it as in the Full Proof ("Theorem 2.1.1" becomes "Theorem 2.1.1", "Proposition 2.1.1" or "Lemma 2.1.1" by tier; keep the number).
- Proof at the level experts expect: keep every step that needs an idea or is not standard; state routine verifications in one phrase ("a direct computation shows ...", "by induction on k ..."); cite standard facts by name; do not track constants beyond what the argument needs. Never invent a step that is not in the Full Proof; never change the route.
- Results of this part are cited by their number: the child units listed below (statements given) and library results from the Full Proof appendix (given below with their proofs). In the journal version, either use a library result with a short phrase, inline a short argument, or state it as a lemma inside your text; do not reproduce long routine proofs.
- Where you omit a verification, add a pointer "(Full Proof, <number>)" to the Full Proof theorem or appendix entry (for appendix entries use their number, e.g. "Full Proof, Lemma 2.1.1.A5"), so that a reader can find the complete argument. Use pointers sparingly, at most one per omitted step.
- Plain markdown with Unicode mathematics, in the notation of the Full Proof. No talk about the Full Proof's process, Lean, the editor or this task.

Return a single JSON object in a ```json fenced block: {{"text": string (the markdown of this unit), "omitted": [strings: one line per omitted verification]}}
