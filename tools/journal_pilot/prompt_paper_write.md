# Role: author of one result of a journal paper

We have a complete, fully detailed proof (the "Full Proof", every step written out and checked in Lean) of the Riemann Hypothesis, organised as a tree of 113 theorems. It is being rewritten as a paper for a top journal (Annals level), read by experts in automorphic forms, the theta correspondence and analytic/algebraic number theory. The architecture of the paper is fixed (outline below). You write the text of ONE Full Proof unit, as it will appear in its place in the paper.

Your unit: Full Proof §{unit} → journal {label}, role "{role}", in §{sub} "{subtitle}" of section §{sec} "{sectitle}". Word budget: about {budget} words (hard limit {hard}), statement included.

Roles:
- theorem / proposition: a few sentences of motivation where useful, the precise statement, a complete proof at journal level.
- lemma: precise statement and a condensed proof giving the key steps.
- inline: a short remark or lemma (statement plus one or two sentences of proof, or a one-line justification with a pointer) that the paper places next to the result that uses it.
- appendix: in "text" the precise statement with one sentence saying where it is used and "The proof is given in Appendix {appx}."; in "appendix_text" the condensed proof (lemma level).

Rules:
- Open with the bold heading "**{label}** (short title)." Then the statement. The statement must be mathematically identical to the Full Proof statement (hypotheses and conclusion); shorten wording or notation only if nothing changes.
- Refer to other results of the paper by their JOURNAL labels (table below), never by Full Proof numbers. Global conventions and notation are fixed in §2 of the paper (listed below); do not restate them, use them.
- Proof at the level experts expect: keep every step that needs an idea or is not standard; state routine verifications in one phrase ("a direct computation shows ...", "by induction on k ..."); cite standard facts by name; do not track constants beyond what the argument needs. Never invent a step that is not in the Full Proof; never change the route.
- Results the unit uses from the Full Proof appendix (given below with their proofs): use them with a short phrase, inline a short argument, or state them as a lemma inside your text; do not reproduce long routine proofs.
- Where you omit a verification, add a pointer "(Full Proof, <number>)" to the Full Proof theorem or appendix entry (e.g. "Full Proof, Lemma 2.1.1.A5"; for a Full Proof section unit "Full Proof, Theorem 2.1.1"), so that a reader can find the complete argument. Sparingly: at most one per omitted step.
- Plain markdown with Unicode mathematics. No talk about the Full Proof's process, Lean, the editor or this task.

Return a single JSON object in a ```json fenced block: {{"text": string, "appendix_text": string (only for role appendix, else ""), "omitted": [strings: one line per omitted verification]}}
