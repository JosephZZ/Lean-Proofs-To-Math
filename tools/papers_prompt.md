# Organize the meaning-unit tree into papers

Below is the current tree of meaning units from a decomposition of a very large Lean proof of the Riemann Hypothesis. Each line: unit id, [status or kind; importance; number of children; exclusive pending lines], one-line statement. Indentation = tree depth. "skeleton" = established, "active" = not yet split, "claimed_known"/"known_confirmed" = cited literature, "section" = grouping node.

Task: propose how these units organize into PAPERS. A paper is a relatively independent, complete piece of mathematics with one main theorem (or a coherent set of results), that a mathematician would accept as a paper; its sections are meaning units (or small groups of sibling units). Because the whole proof is enormous, the papers vary in size:
- grade 4: a major, breakthrough-level paper (big new work);
- grade 3: a paper with a solid main theorem, or an informative paper;
- units that are only sections/lemmas of a paper get no paper of their own.
Papers can cite each other (one paper's main theorem is an input of another); say which. Cited literature units are not papers of this project; list them as citations of the paper that uses them. Some papers may be incomplete (parts still "active", i.e. need further splitting); say so.

Use the tree structure: usually a paper = a unit plus (part of) its subtree, cut where a descendant is itself big enough to be its own paper. A deep subtree may become its own paper. Be concrete: every unit id should appear in exactly one paper (as main theorem or section), or be marked as cited literature, or as "absorbed" (too small, goes into a section of its parent). Prefer fewer, coherent papers over many tiny ones.

Output ONLY JSON:
{"papers": [{"id": "P1", "title": "...", "grade": 4|3, "main_unit": "U...", "main_theorem": "one plain sentence", "sections": [{"units": ["U..."], "title": "..."}], "cites_papers": ["P.."], "cites_literature": ["U.."], "completeness": "complete|mostly|partial", "why_a_paper": "1–2 sentences"}],
 "dependency_story": "<=6 sentences: how the papers fit together to prove RH",
 "notes": ["problems seen: duplicates, units that do not fit, etc."]}
