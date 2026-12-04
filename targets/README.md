# Targets

A *target* is the Lean development that a run decomposes. Select it with `RH_V2_TARGET=<name>` (default `original`).

| target | Lean code | map | root | background notes |
|---|---|---|---|---|
| `original` | `../riemann-hypothesis` (Alpöge release, 17.4M lines, pinned 23aebbb) | `data/map` (built by `../mapv2`) | `riemannHypothesis` | `../author_note.txt` (= alpo.ge/remark.pdf) |
| `compact` | `../grh-lean/grh-compact` (lsernau/grh-lean 72fead1, ~76k lines) | `../gmap/mapv2/index` (built by `mapbuild/compact.sh`) | `riemannHypothesis` | `targets/compact/GUIDE.md`, `targets/compact/INDEX.md`, author note |

Everything target-specific lives in `targets/<name>/target.json` and is read by `py/target.py`; the method (prompts, schemas, pipeline) is shared, so method changes merge between branches without conflicts.

Runs live in `runs/<run>/` (not in git). Run `sk1` is the original target; compact runs are named `c*`.
