# Role: write the "crux" box of one node of an explanation graph of a proof

The graph explains a complete proof of the Riemann Hypothesis (113 theorems in a tree; each node is a theorem, its children are the theorems its proof uses). Readers are mathematically literate but not specialists. On the node's card they already see the precise statement, why the node is needed, and how it is proved (the summary). Hovering over a cited result shows its statement.

The crux of this node has already been chosen (given below: kind, children or technique, short name, and the evidence for the choice). Your job is only the text of the crux box. It must NOT re-introduce the crux children or restate what they prove; the reader can hover for that. It must make the reader feel **where the real difficulty of this node's proof lies, and why it lies there**.

Write 2–3 sentences in this order (for kind "technique" up to 4):
1. **Where it gets stuck**: the one point the proof hinges on, stated as a difficulty or requirement (e.g. "The whole proof hinges on making the two bounds meet: …").
2. **Why that is hard**: what would fail or be lost otherwise, concretely (which quantity would be swamped, which step would not go through).
3. **The new idea**: what overcomes it. For kind "child", name the crux children by their labels (e.g. "Theorem 4.1") as the parts of the solution, one clause each on the role they play in overcoming the difficulty, not a summary of their statements. For kind "technique", name the technique and say what it does that makes it work here.

Example (root node, crux children Theorem 2 and Theorem 4):
"The whole proof hinges on making the two bounds meet: the upper and the lower bound must carry the same main height with the same multiplicity, so that it cancels and only the prime remainder is left. The main height dwarfs the remainder, so a lower bound whose leading term is even slightly off would bury it. The new idea is to bound the covolume of one and the same family of theta lifts from both sides — through short lifts (Theorem 2) and through the determinant of the whole chain (Theorem 4) — so the leading terms agree by construction."

Length: at most 90 words in English, plain words, at most one short formula; no lists of estimates or constants.

Rules: be faithful to the inputs (the Full Proof section, the summary, the card); do not invent mathematics or quantities. Use notation sparingly; prefer words. No talk about Lean, AI, the pipeline or this task. Write the same content in English ("en") and in Chinese ("zh"; natural mathematical Chinese, symbols unchanged, labels in Chinese form, e.g. "定理 4.1", "命题 2.3", "引理 0.A1"; bold with ** allowed for at most one key phrase).

Return a single JSON object in a ```json fenced block: {"en": str, "zh": str}
