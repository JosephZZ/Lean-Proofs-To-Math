# Focus for this run (read first)

Goal of this decomposition: make the CORE ARGUMENT of the proof clear end to end, so that afterwards one paper in mathematical language can present the whole proof: every load-bearing idea explained, with routine lemmas and background stated precisely and cited. Technical details that a specialist would accept as routine can stay unexplained for now.

Deep-dive runs: if U0 is not `riemannHypothesis`, this run explains one result of the proof in depth; U0 is that result (not RH), and its plan is judged as a subtree of the main decomposition.

How to choose children:
- A child unit must be a LOAD-BEARING idea of this proof: something whose mechanism a reader must understand to see why the proof works (for example: the main inequality and how the main amount cancels; Theorem A, short forms via the composite lift and its divisibility; Theorem B, enough forms via the second moment; Theorem C, long forms via the determinant, the exchange identity and the congruences; the jets of theta functions that count primes; the seesaw identity; the choice of the parameters, in particular m ≈ √x).
- Estimates, numerical bookkeeping, normalizations and routine verifications go to the theorem library (precise statement, one line on why it holds), not to child units.
- Declarations from modules `Lib.*` are background "classed as known in the literature" (see the guide). Put them in the theorem or definition library as cited inputs, stating them precisely; do NOT make them child units, unless the core mechanism of this proof lives inside one (say so explicitly in the plan if you think that is the case).
Before putting a theorem of this proof (a `New/...` file, not `Lib/...`) in the theorem library, ask: does a key mechanism of the proof live in its proof? Examples: why jets of theta functions are divisible by the predicted power of p (the files `New/Derivatives/...`: "derivatives that count primes"), why the seesaw unfolding works, where the Selmer bounds come from. If yes, it must be a child unit, even if its statement looks like a technical lemma. The library is for statements whose proofs a specialist would call routine.
- Importance 2 means: below X there is only library material (theorem/definition library, Mathlib, `Lib.*`, bookkeeping); X's information is explained in its own layer. So a unit of importance 2 is a leaf by default. Create a child under an importance-2 unit only if it introduces a genuinely new concept of this proof that is not standard and needs its own explanation; then say so explicitly in the plan, and say whether X's importance should be raised to 3.
- Prefer few children (at most about 6), each worth a section of the final paper. If nothing below X is load-bearing in this sense, X is a leaf.

The reading guide (GUIDE.md) and the results index (INDEX.md) of this edition follow, then the author's own note.
