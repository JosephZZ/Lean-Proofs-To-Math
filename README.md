# Lean Proofs to Mathematics

Method code for turning a large Lean 4 formal proof into mathematics that people can read: a tree of
*meaning units*, each with a short core idea and a paper-style proof in ordinary mathematical language, every
piece tied to the Lean code and checked by rebuilding it in Lean from the text alone.

It was built for the Lean proof of the Riemann Hypothesis (the root theorem is Mathlib's `RiemannHypothesis`).
The proof is Levent Alpöge's, with Claude. The results are published separately:

- **Product repository:** <https://github.com/JosephZZ/Understanding-the-Riemann-Hypothesis-Proof> — the
  explanation of every theorem, the Detailed Proof in Human Language (`long_paper.md`), the reorganised Lean code
  and the rebuilt proofs.
- **Site:** <https://josephzz.github.io/Understanding-the-Riemann-Hypothesis-Proof/> — the Explanation Graph, the
  Full Proof as a concise journal-style paper
  ([journal.html](https://josephzz.github.io/Understanding-the-Riemann-Hypothesis-Proof/journal.html)), the
  Detailed Proof, and a description of the method
  ([method/](https://josephzz.github.io/Understanding-the-Riemann-Hypothesis-Proof/method/)).
- **This repository:** <https://github.com/JosephZZ/Lean-Proofs-To-Math> — the code, prompts and schemas that
  produced them. The full method specification is [METHOD.md](METHOD.md) (in Chinese).

## The method in brief

(Summarised from METHOD.md §1 and §3.)

- **Understanding as recursion.** A proof of millions of lines cannot be explained at once. Each step answers
  one local question instead: assuming the results this part depends on are understood, can this part be
  understood? Those results are explained in turn, at their own place in the tree.
- **A fixed receiver sets the granularity.** The receiver is a mathematician with a graduate background, played
  by a model that sees only human-language text. A unit has the right size when this reader can take it in one
  step: given the unit's statement, its one- or two-sentence core idea and the statements of the results it
  cites, the reader must be able to reconstruct the proof.
- **Every unit has a Lean interface.** Each meaning unit corresponds to a Lean theorem (with its definitions and
  statement). A coverage check makes sure every direct dependency of that theorem is accounted for: a child
  unit, an existing unit, the shared theorem / definition libraries, bookkeeping, Mathlib, or a shell.
- **A navigation map.** Before any model call, the dependency graph of the Lean project is clustered into a
  nested map of candidate units (modules whose code is used from outside only through a few exits, the
  conclusions they hand on; blocks of about 2,000 lines), with a query tool
  (`py/nav.py`) so that agents find what a unit depends on without reading the whole development. Units that
  are established are pinned back into the map, which adjusts locally.
- **Five stages.** (1) the Lean proof; (2) recursive naming: split each unit, name the sub-results worth naming
  as child units, summarise the rest; (3) the receiver check: a weaker model rebuilds the proof sketch from the
  summaries only, and gaps lead to a new name, a sentence of detail or a re-split; (4) translation and formal
  verification: a precise paper-style proof per unit, then a Lean prover that sees only the human text rebuilds
  the proof in Lean (statement fidelity is checked by blind back-translation), and what Lean adds is written
  back; (5) the navigable explanation graph.
- **The original proof is never changed.** The Lean code is also delivered reorganised by meaning unit, byte for
  byte, and still compiles (`tools/reorg/`).

## How the code is organised

| path | content |
|---|---|
| `py/` | the pipeline: map rebuild and layout (`rebuild.py`, `layout*.py`, `grouping.py`), navigation (`nav.py`, `source.py`), the unit store and shared libraries (`store.py`), observation and coverage (`obs.py`, `coverage.py`), pinning (`pin.py`), the per-unit workflow and model client (`pipeline.py`, `model_client.py`, `lean_verify.py`, `lean_inputs.py`), the monitor (`watch.py`), restructure audits and importance recalibration (`restructure.py`, `recalibrate.py`), the long-paper assembly (`assemble.py`), configuration (`rhconfig.py`, `rhpaths.py`) |
| `prompts/`, `schemas/` | the prompt and JSON output schema of each role (splitter, plan review, prover, editor, Lean prover, back-translation, verifier, claim, recalibration), plus the reader-card and summary-check prompts |
| `targets/` | target definitions (`target.json`: Lean project, map, root theorem, background notes, literature modules); see [targets/README.md](targets/README.md) |
| `mapbuild/` | building the map of the compact target (no model calls) |
| `lean_stage/` | the Lean and refine stages after the per-unit runs: launcher environment (`env.sh`), the refine stage (`refine.py`, `refine_rollout.py`), appendix review and write-back (`review_levels.py`, `appendix_writeback.py`, `pin_level2.py`), re-proving theorem-library entries in Lean (`lib/`), the library pilot (`libpilot/`), run snapshots (`make_copy.py`) |
| `tools/` | the later stages, one folder per stage: receiver test and its repair loop, statement fixes, why/how/crux texts, fidelity re-checks, the journal-style paper, reader cards, navigation statistics, ablations, and the Lean reorganisation (`reorg/`); see [tools/README.md](tools/README.md) |
| `bin/` | `config.sh` and `paths.sh` (configuration for bash), `checkout` (an immutable run checkout of a commit), `codeinfo` (code identity for run logs) |
| `tests/` | acceptance tests; `tests/run_all.sh` runs them all |

Model runs (`runs/`), the map and store data (`data/`) and the later-stage work tree are not part of the
repository; small result summaries cited by the tools are (for example `tools/ablation_tools/summary*.json`).

## Configuration

Settings are `KEY=VALUE` lines without shell syntax. They are read, in order of precedence, from the
environment, from an untracked `config.local.env` at the repository root (git-ignored), and from `config.env`.
A leading `~` is expanded. [config.example.env](config.example.env) documents every key.

- `config.env` holds the shared settings of the compact target (`RH_V2_TARGET=compact`, `LEAN_INPUTS`, the
  source branch). Its directory values (`RH_HOME`, `RH_RUNS`, `RH_DATA`, `RH_WORK`, `RH_REPORTS`) are
  placeholders.
- Put this machine's values in `config.local.env`. The scripts under `tools/` and `lean_stage/` take their paths
  from `py/rhpaths.py` (Python) and `bin/paths.sh` (bash):
  - `RH_ROOT`: the work root that holds `rh-work/` (the later-stage work tree, `WORK=$RH_ROOT/rh-work`) and the
    code checkout. Default: two levels above the checkout when that directory holds `rh-work/` (layout
    `$RH_ROOT/rhw/<checkout>`); otherwise required.
  - Optional: `RH_TMP`, `LEAN_PROJECT`, `RH_CODEX_BIN`, `RH_CODEX_HOME`, `RH_PYTHON`, `LEAN_BIN_DIR`,
    `TEXLIVE_BIN`, `RH_PATH_PREFIX`.
  - `RH_ACCOUNT` / `RH_ACCOUNT_SPARE`: the Claude Code config directories the runs use.

Example `config.local.env`:

```
RH_ROOT=/srv/rh
RH_HOME=/srv/rh
RH_RUNS=/srv/rh/runs
RH_DATA=/srv/rh/data
RH_CODEX_BIN=/opt/codex/bin/codex
```

The pipeline needs Python 3.12 with `jsonschema` and NetworkX, Lake with the Lean project's locked toolchain and
its compiled artifacts, the Claude CLI and the Codex CLI, `strace` and Git. The Lean projects themselves are not
included: the original release (`riemann-hypothesis`, pinned 23aebbb) and the compact version `grh-compact` from
[lsernau/grh-lean](https://github.com/lsernau/grh-lean) sit next to the checkout (see `targets/`).

# Pipeline reference (V2 infrastructure)

This workspace implements METHOD.md §6.2 items 1–7 using Python, SQLite and the existing compiled Lean project. Run commands from the repository root. Python 3.12, Lake, the project's locked Lean toolchain and its compiled artifacts are used. The Task A map and store commands make zero model calls.

```bash
tests/run_all.sh
python3 -B py/obs.py U0
```

## Map and navigation

- `py/rebuild.py` creates `data/map/index.sqlite` and `data/map/uses.bin` from the initial Map v2 build. It copies a fixed set of source and raw graph tables into a fresh database, reruns compression and bucketing, restores the initial build's deterministic bucket labels by matching bucket contents, and verifies both recorded digests. Move an existing live index aside before invoking `PYTHONHASHSEED=0 python3 -B py/rebuild.py`. The command preserves the separate meaning-unit store. Rebuilding for a new run therefore requires a fresh store as well.
- `py/layout.py` and `py/layout_rules.py` implement shared module layout, chain compression and bounded bucketing. `py/grouping.py` contains the k-exit regrouping functions used for local changes.
- `py/source.py` reads exact UTF-8 spans from original Lean source using compiled declaration metadata. It reads reference positions for signature definitions and batches external statement lookups through Lean. Successful checks are cached in `data/map/checks.sqlite`. Clear that cache if the Lean environment changes. `py/lean_syntax.py` supplies the lexical helpers for signatures and provider scans.
- `data/map/hashes.json` is the build record for the unmodified initial index. `index.sqlite` stores declarations and module data. `uses.bin` provides forward and reverse dependency edges plus initial exit flags.

`python3 -B py/nav.py COMMAND ...` returns JSON with current human-language annotations. Commands:

| Command | Result |
| --- | --- |
| `unit MODULE` | Module exits and statements, parent, largest children and up to three layers of wrapper expansion |
| `find FRAGMENT` | Up to 20 declaration matches |
| `stmt NAME [NAME ...]` | Exact signature through `:=` when project source exists, or batched Lean `#check` for external names |
| `def NAME` | Full project definition source and annotation |
| `proof NAME --role splitter\|editor\|lean_prover [--forbid NAME] [--json]` | Full theorem declaration including the proof. Raw mode writes source bytes to stdout and annotation to stderr. JSON adds location and annotation. The Lean prover role requires at least one forbidden theorem and the flag can be repeated. |
| `uses NAME`, `usedby NAME` | Bounded groups of direct dependencies or users, with totals |
| `path FROM TO` | A shortest dependency path with module and exit information for each step |
| `providers NAME` | Bounded source scan for theorem arguments at call sites |
| `lib LEAN_NAME` | Current entry plus its version history in the shared libraries |

Pass `--role lean_prover` to enable the read-only command allowlist for `stmt`, `def`, `find` and `uses`. The workflow runner also accepts `["check", "FULL_LEAN_FILE"]` from that role and returns compiler diagnostics, remaining goals and whitelist violations.

## Meaning units and shared libraries

`py/store.py` provides the `Store` Python API. `data/store/store.sqlite` keeps the independent unit DAG, declaration ownership and the three versioned library tables. U0 is inserted automatically. The libraries start empty. Use canonical Lean names for store keys.

```python
from store import Store

store = Store()
store.add_unit("U0.1", ["rhOfAll"], statement="…", parent_role="…", importance=4)
unit = store.unit("U0.1")
store.update_unit("U0.1", core_idea="…")
store.write("theorems", "SomeLemma", "U0.1", "…")
store.update("theorems", "SomeLemma", "U0.1", "…", expected_version=1, status="final")
```

Run examples with `PYTHONPATH=py`. `add_unit` creates a draft and its creator edge. Use `add_edge(source, target, role=…)` for another unit’s use and `remove_edge` to withdraw an abandoned use. The first run allows one theorem per unit. Competing drafts may propose the same theorem. A parent close either claims the theorem or redirects its use to the already active unit. The creator path supplies the parent chain independently of other uses. `history(name)` returns all library versions. Use `definitions` with a null text for name-only registrations and `bookkeeping` with a category in the text field. Bookkeeping shows its category and remains marked `未翻译`. `pending_sync(unit)` lists revised references for that unit and `acknowledge_sync(unit, reference)` clears a resolved marker.

## Observation, coverage and closure

- `python3 -B py/obs.py U0` emits the nine observation rows as JSON. Row 4 contains the complete theorem declaration. Row 6 contains the full graph neighborhood. Row 8 includes the creator chain, siblings and other recorded users with their roles.
- `python3 -B py/coverage.py THEOREM PROPOSAL.json` emits normalized rows and errors and exits nonzero on a coverage error. The JSON format is `{"children":["ChildTheorem"],"rows":[{"name":"ChildTheorem","destination":"child_unit","target":"ChildTheorem"}]}`. Destinations are `child_unit`, `existing_unit`, `theorem_library`, `definition_library`, `bookkeeping`, `mathlib` and `shell`. Unit destinations require a target theorem and apply the dominance rule in review r9. Shells recursively extend coverage to their direct dependencies and are excluded from the proof whitelist. Ordinary definitions and library dependencies get automatic destinations. A theorem-library row exceeding `--review-lines` of transitive project code is marked `needs_review` for the editor. The default is 3,000 lines.
- `py/pin.py` exposes `close_parent(unit_id, status)` for the workflow. To invoke it manually after validation use `python3 -B py/pin.py UNIT passed` or `python3 -B py/pin.py UNIT lean_open`. The hook recomputes only the affected map subtree, activates retained drafts and stores the Lean exit names as module references. `forced_exit` in the map database records the calling parent theorem and timestamp in the same transaction. The hook returns the affected scope and count of recalculated modules.
- `tests/test_a.py` is the seven-part acceptance suite. `tests/run_all.sh` runs it and propagates failures. The pin test mutates an isolated database copy.

## Per-unit workflow and live monitor

Task B adds the four prompts in `prompts/`, their output schemas in `schemas/`, and a separate schema for the blind back-translation. The workflow requires Python's `jsonschema`, Codex CLI, Claude CLI, `strace`, Git, and the existing Lake environment. The acceptance tests use model fixtures.

```bash
tests/run_all.sh
python3 -B py/watch.py RUN --once
```

`python3 -B py/pipeline.py RUN --only U0` starts a real model run when invoked without `--mock FIXTURE.json`. The default `--stage skeleton` establishes units after coverage, plan review and the prover's sufficiency test. It activates and pins children, stores the prover's draft and review history, and writes draft library entries. Use `--stage full` to run authoring and Lean verification as well.

Run `python3 -B py/pipeline.py RUN --stage write --only UNIT` to switch an existing skeleton run to authoring and Lean verification. Use a copy of the run to preserve the original for further skeleton work. Omit `--only` to write all established skeletons. The author uses the accepted plan, and the final paper and Lean report are stored alongside it. Children and map exits are fixed in this mode.

Omit `--only` to process queued children after their parents close. `--parallel K` sets concurrent unit slots, `--max-units N` limits units selected during the invocation, and `--lang` selects the human-language output. Use the same run name, stage and configuration to resume. Pass `--resume-paused` to acknowledge existing alarms and resume paused units. The monitor shows established skeletons as done. `--queue-order coverage` (the default) dispatches the units with the largest exclusive pending dominator subtree first, then by importance and depth; the sizes come from `runs/RUN/queue_sizes.json`, which a background thread refreshes every 20 minutes (`--queue-order importance`, or a missing cache, gives the importance-first order). `python3 py/coverage_progress.py RUN --top 15` prints the coverage buckets, the COVERED headline (library/bookkeeping + cited + deduped) and the largest pending subtrees.

The Lean prover gets the paper, the statements, the correspondence, the skeleton, the project definitions, and only the dependencies the paper cites (`LEAN_INPUTS=paper_cited`, the default; `py/lean_inputs.py:paper_cited`). Each kept or dropped dependency is recorded with its reason in `units/ID/lean-inputs-N-audit.json`. `LEAN_INPUTS=all` (config.env or environment) restores the inputs of the reported runs: every direct dependency plus `standard_tools`, the declarations the hidden original proof cites.

Each run copies the initial map into `runs/RUN/map/` and creates its own store. The manifest records model IDs and reasoning efforts, map and prompt hashes, Git commit, library versions, pin operations and pending synchronization flags. The monitor displays synchronization flags for affected units. `units/ID/state.json` contains the cursor, editor confirmations and role sessions. The same directory holds role results, coverage diagnostics, paper and Lean artifacts, and an append-only `events.jsonl`. `alarms.jsonl` records navigation and retry limits, repeated navigation or Lean errors, prolonged silence, unchanged outputs and unauthorized tool or file access.

The splitter and plan reviewer (`plan_review`) can make as many navigation requests as they need. The author (`editor`) and Lean prover still receive an alarm and a request for a final answer at 30 navigation steps, with a pause at 60. For each role in a unit, the monitor raises `repeated_nav` on the second request with the same command and arguments and `revisit` on the 11th command naming the same declaration. Unambiguous short names and full names of indexed declarations count together for `revisit`. These two alarms are advisory. Three other unacknowledged alarms still trigger an automatic pause.

Observation row 10 uses dominator trees computed from that run's packed dependency graph. The runner precomputes U0's tree at startup. Each other theorem's tree is computed on its first observation. The cache lives in `runs/RUN/dependency-statistics/` and is reused on resume. The reported module and annotation come from the current run map and store.

- `py/pipeline.py` owns the queue, checkpoints, role inputs, validation, and closure transaction.
- `py/model_client.py` handles CLI sessions, JSON recovery, read tracing and navigation requests. Each role runs from its own temporary working directory outside the repository. The runner mediates argument arrays for `nav.py` and runs Lean checks in the unit’s directory.
- `py/lean_verify.py` generates Lean skeletons, recovers library dependency edges, and applies the same compiler audit to reconstruction, alternative proofs and the independent translation’s equivalence theorem.
- `py/watch.py` tails run telemetry and writes deduplicated alarms. Use `--once` for a snapshot.
- `tests/test_b.py` exercises the workflow with a synthetic proof graph and actual Lean compilation.

## V2-H

Splitter, plan review, and editor navigation folds registered shell chains to their first non-shell dependency and groups bookkeeping entries within each displayed list. Use `unfold NAME` or `unfold LIST-ID` from the same run to recover the names. CLI readers can select the same view with `--role splitter`, `--role plan_review`, or `--role editor`. A shell chain follows a sole dependency or a unique dependency among bookkeeping side dependencies. Coverage from established units takes precedence over provisional coverage from current approved plans. Equally authoritative conflicting classifications leave the declaration visible.

Those roles can use `note NAME "One sentence."` during a run to annotate a declaration or module. The store retains all notes and navigation shows the newest three per target, marked unverified with the author role and unit. Each note can contain up to 300 characters on one line. The monitor shows notes authored per unit, and the navigation loop alarms skip note commands. Coverage checking and the Lean whitelist use the full graph. The prover, Lean prover, and back-translator receive their existing payloads.

## V2-I

Splitter, plan review, and editor can use `door THEOREM` to propose a map exit without creating a meaning unit. The theorem must be a strict transitive dependency of the current unit's theorem. The program excludes unit theorems, registered shells, and bookkeeping in the current plan. It rolls back a local trial pin and accepts the proposal if the resulting module has at least 300 source lines.

Pending proposals survive resume. At establishment the runner rechecks them against the final plan and current map, then applies eligible doors in the unit-pin transaction. Navigation marks active exits with `[door]`. The monitor reports proposals, current acceptances, and applications per unit. The manifest lists active doors and records pin operations with their kind, role, and unit.

Run `python3 -B py/pin.py unpin_door THEOREM --run RUN` to remove an active door. This recomputes the affected map subtree, logs the removal, and refreshes the run manifest.

## V2-R restructure audits

`python3 -B py/restructure.py RUN --plans DIR --phase 1|2 [--dry-run]` applies the restructure-audit plans in `DIR/*.raw.json`. Phase 1 applies `cite_known` and `dedupe`; phase 2 applies `group`, `merge` and `flatten`. `restate` is never applied (`--restates` lists the proposals). When audits overlap, the audit closest to the affected unit wins and the others are reported as conflicts or duplicates.

- Each action runs under the dispatch lock in one short transaction and rechecks every unit's checkpoint. A unit that is being worked on is never touched; its action is deferred, and running the phase again applies it once the unit is idle. Applied actions are not repeated.
- A cited skeleton becomes a branch claim (`claimed_known`, `branch_claim`, source `restructure_audit`) and withdraws its not-started descendants. A cited waiting unit is parked like a queue claim. `deduped` units carry `duplicate_of`, are never queued, count as covered by reference, and withdraw their not-started descendants. `pipeline.py RUN --unpark UNIT` restores either.
- A group creates a section node (`kind: section`, status `skeleton`, no theorem binding, id `PARENT.sN`). Its members keep their records, subtrees and edges; only the tree parent moves. Sections are never queued or dispatched. Observation, the established-branch sweep, duplicate notes and the parent-role edge update look through them.
- A merge or flatten marks the source `merged` with `merged_into`, or withdraws it if it never started, and moves its children to the destination (or to the section the plan names). Edges, which record Lean use, are unchanged. A merged unit's coverage rows stay in navigation folds, and the destination's Lean scope may use what the merged unit used.
- Every action is journaled with the previous rows, edges, provisional folds and checkpoints in `runs/RUN/restructure_journal.jsonl`. `--revert ACTION_OR_OP_ID` and `--revert-all` restore them, newest first. Outcomes go to `runs/RUN/restructure.jsonl`.

`python3 -B py/recalibrate.py RUN --dry-run|--apply|--revert` re-scores importance on the global paper-size scale (prompts/splitter.md, 重要度). Every `active` or `skeleton` unit below level 2 is scored by the author model (`plan_review` transport, prompt `recalibrate`), one branch per call (whole level-2/3 subtrees, ≤ 80 units). Each call gets the ancestor chain, the fixed anchors (U0 = 5 and all level-1/2 units) and each unit's statement, core idea, current score, status, descendant count and exclusive pending lines (`queue_sizes.json`). Level 1 maps to 2, and a child is clamped to its parent. Model scores are cached in `runs_recalibrate/scores.json`, so `--apply` only calls the model for units created since the last run. `--apply` writes in one short transaction under the dispatch lock: `importance`, `importance_prev` (set once) and `importance_recalibrated_at`. `--revert` restores `importance_prev` byte-exactly. `runs_recalibrate/table.tsv` lists old/model/new per unit.

**Leaf mode.** A unit whose importance is ≤ 2 when its splitter is called is a leaf. The splitter payload carries `leaf_mode`, and the checkpoint records `leaf_mode` and `split_grade`. A leaf plan with child units fails coverage as a leaf violation. Plan review sees `leaf_mode` too, and the plan-review and close stages also reject such a plan, so a leaf's children are never created. A plan split before a recalibration keeps the grade it was split under (`split_grade`, else `importance_prev`), so a unit already mid-split keeps its plan; new children are clamped to the parent's current grade.
- `--clean-verdicts [--since T] [--until T] [--dry-run]` removes `unverifiable` verifier attempts with no web-search event written after the Codex quota failure (2026-11-25T12:11Z). It is journaled and revertable as `verdict-cleanup`.
