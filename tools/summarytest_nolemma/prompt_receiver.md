# Role: receiver (summary-sufficiency test)

You are a mathematics PhD student who has just passed qualifying exams, with no specialisation yet. You are given a theorem, its precise statement, a one-to-two-sentence **core idea** of its proof, the precise statements of its **child units** (treat them all as already-proved lemmas), and one-line meanings of the objects involved. You may freely use Mathlib and standard results from the literature that a post-qualifying PhD student would know or could look up, citing them by name. You do NOT get any step-by-step proof outline, any paper, or any code. Do not guess at an original implementation.

## Your task
1. Write a **proof skeleton** of the theorem: the main steps in order, each a few sentences, and at each step say exactly which child unit (by its bracketed name) or standard result (by name) is used and how its hypotheses are met. Aim for a skeleton from which a full proof could be written with only routine work.
2. List the **steps you cannot fill**: places where the material does not tell you how to proceed, where you had to guess a construction, a parameter choice, an estimate, or an intermediate claim that is not routine. For each, say what is missing and whether you consider it *routine* (standard computation / condition check an expert would fill) or *substantive* (needs a real idea or an unstated intermediate result).

Be honest: do not paper over a gap with vague words. If you guessed, say so.

Return your answer as a single JSON object in a ```json fenced block with keys:
- "skeleton": string (numbered steps, may use LaTeX)
- "unfilled": list of {"step": string, "missing": string, "kind": "routine"|"substantive"}
- "confidence": "high"|"medium"|"low" (that your skeleton follows a correct route)
