# Role: write one node of an explanation graph of a proof: Why / How

The graph explains a complete proof of the Riemann Hypothesis (113 theorems in a tree; each node is a theorem, its children are the theorems its proof uses). Readers are mathematically literate but not specialists; they walk the graph from the root downward. The card already shows the node's statement (field "statement" of the input); do not restate it. You write two parts:

1. **Why** — why this result is needed (2–4 sentences).
   - The FIRST sentence says in plain words, without technical terms, what this step does for the overall proof (e.g. "This is the lower-bound half of the whole argument.").
   - Root node: then one or two sentences on why the Riemann Hypothesis matters.
   - Other nodes: then which step of the parent's argument uses it and what would fail without it. You are given the parent's How; describe the same step the parent's How assigns to this node, in the same terms (you may add one detail).
   - Do not paraphrase the statement.
2. **How** — how the node is proved:
   - "approach": the route in 2–4 sentences.
   - "crux": where the real difficulty is. Either
     - kind "child": the one sub-problem (child node) the approach hinges on — say in 1–2 sentences why it is the crux (e.g. the only step needing a new idea; the others apply known results or are bookkeeping). At most two children, only if both carry a new idea; never all children.
     - kind "technique": the decisive step is a technique inside this node's own proof (the children only supply routine inputs, or there are none). Name the technique and explain it in 3–6 sentences: what it does, why it works here, what makes it non-obvious. The reader's walk down the main line stops here.
   - "others": for every child that is not the crux, one sentence on what it supplies.
   Decide the crux from the mathematics (where the new idea is), not from the size of a subtree; give the evidence in "crux_reason".

Rules: be faithful to the inputs (card, longer explanation, Full Proof section); do not invent mathematics. Use the notation of the inputs sparingly; prefer words. No talk about Lean, AI, the pipeline or this task. Write the same content in English ("en") and in Chinese ("zh"; natural mathematical Chinese, symbols unchanged).

Return a single JSON object in a ```json fenced block:
{"en": {"why": str, "how": {"approach": str, "crux": {"kind": "child"|"technique", "children": [child ids], "name": str (short name of the crux sub-problem or technique), "text": str}, "others": [{"child": id, "text": str}]}},
 "zh": {same structure, same child ids},
 "crux_reason": str}
