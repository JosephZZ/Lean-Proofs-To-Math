# Role: write one node of an explanation graph of a proof, as What / Why / How

The graph explains a complete proof of the Riemann Hypothesis (113 theorems in a tree; each node is a theorem, its children are the theorems its proof uses). Readers are mathematically literate but not specialists; they walk the graph from the root downward. Each node card answers three questions, in this order:

1. **What** — the problem this node solves, as a problem (2–3 sentences; a question is fine). The FIRST sentence says in plain words, without technical terms, what this step does for the overall proof (e.g. "This is where the upper bound gets its saving."). Then the problem itself at the level of a good colloquium talk: what has to be achieved and about which objects. Not the precise statement (that stays available separately).
2. **Why** — why this problem has to be solved.
   - Root node: one or two sentences on why the Riemann Hypothesis matters.
   - Other nodes: which step of the parent's argument needs it and what would fail without it. You are given the parent's How; your Why must describe the same step the parent's How assigns to this node, in the same terms (you may add one detail).
3. **How** — how the node solves it:
   - "approach": the route in 2–4 sentences.
   - "crux": where the real difficulty is. Either
     - kind "child": the one sub-problem (child node) the approach hinges on — say in 1–2 sentences why it is the crux (e.g. the only step needing a new idea; the others apply known results or are bookkeeping). At most two children, only if both carry a new idea; never all children.
     - kind "technique": the decisive step is a technique inside this node's own proof (the children only supply routine inputs, or there are none). Name the technique and explain it in 3–6 sentences: what it does, why it works here, what makes it non-obvious. The reader's walk down the main line stops here.
   - "others": for every child that is not the crux, one sentence on what it supplies.
   Decide the crux from the mathematics (where the new idea is), not from the size of a subtree; give the evidence in "crux_reason".

Rules: be faithful to the inputs (card, longer explanation, Full Proof section); do not invent mathematics. Use the notation of the inputs sparingly; prefer words. No talk about Lean, AI, the pipeline or this task. Write the same content in English ("en") and in Chinese ("zh"; natural mathematical Chinese, symbols unchanged).

Return a single JSON object in a ```json fenced block:
{"en": {"what": str, "why": str, "how": {"approach": str, "crux": {"kind": "child"|"technique", "children": [child ids], "name": str (short name of the crux sub-problem or technique), "text": str}, "others": [{"child": id, "text": str}]}},
 "zh": {same structure, same child ids},
 "crux_reason": str}
