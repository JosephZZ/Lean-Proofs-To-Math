# Later-stage tools

These folders hold the code and prompts of the stages that ran after the pipeline runs (`py/`, `runs/`).
Each folder keeps the name it had in the work tree (`<work>/rh-work/<folder>`), so the relative paths between
folders (`WORK / 'split_apply7' / ...`) still resolve when `tools/` stands in for `<work>/rh-work`. Outputs
(model responses, Codex sessions, per-unit materials, logs) are not included; small result files are.

The scripts of the folders below name no machine path (the older `reorg/` takes its root from `RH_HOME`). Python scripts import their paths from `py/rhpaths.py`, bash scripts source `bin/paths.sh`;
both read the environment, then `config.local.env` (untracked), then `config.env`:

| name | meaning | default |
|---|---|---|
| `RH_ROOT` | work root holding `rh-work/` and the checkout | two levels above the checkout if it holds `rh-work/` (layout `$RH_ROOT/rhw/<checkout>`), else required |
| `WORK` | the work tree the scripts read and write | `$RH_ROOT/rh-work` |
| `RH_TMP` | temp / scratch directory | `$RH_ROOT/tmp` |
| `LEAN_PROJECT` | Lean project | `project` of `targets/$RH_V2_TARGET/target.json` |
| `RH_CODEX_BIN`, `RH_CODEX_HOME` | Codex CLI binary and login | `codex` on PATH; `$CODEX_HOME` or `~/.codex` |
| `RH_PYTHON`, `LEAN_BIN_DIR`, `TEXLIVE_BIN` | Python for `split_apply15/rebuild.sh`; Lean toolchain and TeX Live bin dirs | `python3`; PATH as is |

Example `config.local.env`: `RH_ROOT=/srv/rh` and, if `codex` is not on PATH, `RH_CODEX_BIN=/opt/codex/bin/codex`.

| folder | stage | entry points |
|---|---|---|
| `summarytest_nolemma/` | receiver test material and prompts (reader / judge) | `build_nl.py` (material per unit), `run_nl.py`, `report.py`, `prompt_*.md` |
| `split_apply4/` | naming the propositions a core idea uses (promotions; `overlay.json` for the builders) | `prep.py`, `gen_core.py`, `gen_fix.py`, `apply.py`, `translate_core.py`, `sync_*.py`; `CHANGES.md` |
| `split_apply8/`, `split_apply10/` | Lean-checked statement fixes; the corrections layer read by the builders | `stmt_check.py`; `correct.py` (`prepare` / `run` / `apply`), `verify.py` |
| `split_apply11/` | Chinese translation of changed core ideas | `translate_core.py`, `make_overlay.py` |
| `split_apply15/` | final receiver-test repair loop (reader, judge and core-idea editor: GPT-6.2 Sol via the Codex CLI) | `loop.py` (generated from the previous version by `make_loop.py`), `merge.py` (final state of all units), `mkfinal.py`, `rebuild.sh` |
| `split_apply7/`, `split_apply9/`, `split_apply13/`, `split_apply14/` | data the final loop reads (statement fixes, scoped fixer, previous final states) | `split_apply13/fixer.py`, `scoped.py` |
| `nodefs_test/`, `nodefs_fix/` | receiver test without the definitions list, and its repair rounds | `nodefs_test/run_all.py`; `nodefs_fix/fixer*.py` (one per round), `apply_run.py`, `run_round.py`, `make_core_overlay.py` |
| `wwh/` | Why / How / crux text of the explanation graph | `sw.py` (statement / why / how), `crux_v3.py` (crux box), prompts |
| `fidelity_recheck/` | blind back-translation + Lean equivalence of corrected statements (`recheck.py`, `fix/`) and of definitions (`defpilot/`, `defull/`, `defcheck/`) | `recheck.py`, `defull/verify.py`, `defull/fix_all.py`, `defull/build_supplement.py` |
| `journal_pilot/` | journal-style Full Proof: outline, write / referee / revise per unit, frame, web build | `outline.py`, `paper.py`, `frame.py`, `build_web.py`, `out/pdf/md2tex.py` (PDF) |
| `ablation_tools/` | Lean-stage reruns without the cited-names hint and with paper-cited inputs only | `run_one.py VARIANT RUN UNIT`, `queue*.sh`, `papercited.py`, `analyze*.py`; results `summary*.json`, `per_unit*.csv` |
| `navstat/` | navigation-map statistics | `navmap_stats.py`; `REPORT.md` |
| `reader/` | reader cards and their truthfulness check | `build_cards.py`, `refix_cards.py`, `conservative_fix.py`, `prompts/` |
