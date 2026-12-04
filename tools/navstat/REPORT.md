# Navigation map: actual lookups and exits (2026-12-03)

Script: navmap_stats.py (python3.12; read-only on rh-repro). Numbers: stats.json, units.tsv.

## Semantics
- Live set: reader/manifest.json, 113 units (TR2 46, TR3 66, TR1 1); theorem names from each run store's unit_names.
- Pristine map = rh-repro/data/map-compact (= initial_map rh-notes/rh-local/gmap/mapv2/index; 0 forced exits). TR3 map raw_unit is NOT pristine (pins rewrite it; 184 forced exits: 127 unit pins, 57 appendix_level2 pins). dom tree identical in both.
- Own layer = dominator subtree of the unit theorem minus subtrees of other live unit theorems. Subtree = full dominator subtree. Unit-graph subtree = union over the unit and its descendant units (22 units have descendants outside their dominator subtree).
- Opened = distinct declarations named in navigation commands (stmt, def, proof, lib, uses, usedby, unit, unfold, path), live run only; n = 112 (U0.4.1.1.1.5.4 has no nav logs).

## Task 1: lookups vs region (p10 / median / p90)
| Region | Declarations | Lines |
|---|---|---|
| Own layer | 17 / 41 / 167 | 55 / 136 / 540 |
| Subtree | 18 / 63 / 668 | 57 / 192 / 1,796 |
| Unit-graph subtree | 18 / 79 / 879 | 63 / 285 / 2,367 |

| Role | Opened | Inside own / own | Inside subtree / subtree |
|---|---|---|---|
| Splitter | 0 / 17 / 32 | 0 / 0.059 / 0.17 | 0 / 0.044 / 0.15 |
| Editor | 5 / 33.5 / 61 | 0.035 / 0.091 / 0.18 | 0.013 / 0.065 / 0.14 |
| All roles | 16 / 41.5 / 70 | 0.044 / 0.11 / 0.22 | 0.028 / 0.081 / 0.18 |

- 21% of opened (unit, decl) pairs lie inside the unit's dominator subtree; the rest are definitions (2,114), shared lemmas/other units (1,626), inductive types (186).
- By depth (all roles, medians): d0-2 own 190.5, subtree 889.5, opened 61, inside-subtree share 0.024; d3-4 69/116/57/0.066; d5-6 35.5/45/31/0.085; d7+ 30.5/34.5/38.5/0.11. Opened stays ~30-60 while regions shrink ~25x; share of region read stays ~10% (2-3% at the top).
- Splitter opened nothing in 16 units, editor in 2 (calls exist).

## Task 2: unit theorems on exits
- Pristine map: all 29,836 raw clusters have 1 member and 1 exit (the K=5, tau=3000 merge combined nothing); every declaration is an exit. So "unit theorems are exits" = 100% = every baseline: no signal.
- Discriminating pristine measures:
  - kind=unit (used directly by its dominator parent): unit theorems 83% vs closure theorems 67%, project theorems 21%; size-matched (subtree >= 10/18/50): 82.9/82.7/85.7% vs non-unit project theorems 59.8/65.6/70.0%.
  - dominator subtree >= 300 lines: unit theorems 37% vs closure theorems 0.4%, project theorems 1.2%.
- Final TR3 map (forced by pins, not evidence): 113/113 exits vs 96.7% closure, 91.5% project theorems; 106/113 directly in TR3 forced_exit, the other 7 pinned in TR1/TR2.

## Caveats
- Live run logs only. Own layer cuts only at live unit theorems strictly inside the dominator subtree. Linear-interpolation quantiles.
- Implication for the paper/tweet: in the seed map the "<=5 exits" relaxation is a no-op; the cluster counts with 2-3 exits (FACTS line 18) come from the pinned map. The structure doing the work is the dominator tree (each subtree is reached from outside only through its root) plus the <=15-children display.
