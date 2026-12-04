"""SUMMARY.md after the split_apply3 rerun: method/coverage text kept from the split_apply2 version, counts and tables
recomputed from artifacts/summary_data.json, a before/after section for the 5 rerun units."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[3] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json, collections
A = f'{WORK}/artifacts'
D = json.load(open(A + '/summary_data.json')); rows = D['rows']; gaps = D['gaps']
old = open(f'{WORK}/split_apply3/backup/rh-work/artifacts/SUMMARY.md').read()
head = old[:old.index('## 1. Verdicts')]
R = [('(2026-11-29, updated after split_apply2)', '(2026-11-29, updated after split_apply2 and split_apply3)'),
     ('and their rows below are the rerun. Any gap listed in §3 is a **proposal** only.',
      'and their rows below are the rerun. The five units still partial after that were changed once more (`split_apply3/CHANGES.md`: one text change in the core idea each, a second round for two of them) and rerun with the same procedure (`summarytest/s5/`); their rows below are that rerun.'),
     ('- **U0.3.3.3.1.3.1**', '- **Rerun after split_apply3** (5 units): U0.4.1.1.1.5.2, U0.5.1.2.3.1.1, U0.5.1.3.2.2.2.2.3, U0.5.1.3.2.2.2.2.3.1.1, U0.5.2.1.1.1.1.1.1. The whole earlier folder of each (including any older `prev/`) is kept in `artifacts/<UNIT>/prev/`.\n- **U0.3.3.3.1.3.1**')]
for a, b in R:
    assert head.count(a) == 1, a
    head = head.replace(a, b)
L = [head.rstrip() + '\n']; w = L.append
part = lambda leaf: [r for r in rows if r['leaf'] == leaf]
def cnt(rs):
    c = collections.Counter(r['verdict'] for r in rs); return c['sufficient'], c['partial'], c['insufficient']
w('## 1. Verdicts\n'); w('| | units | sufficient | partial | insufficient |'); w('|---|---|---|---|---|')
for name, rs in (('leaves', part(True)), ('non-leaves', part(False)), ('**all**', rows)):
    s, p, i = cnt(rs); w(f'| {name} | {len(rs)} | {s} | {p} | {i} |')
w('\nBefore split_apply3: leaves 56 / 1 / 0, non-leaves 52 / 4 / 0, all 108 / 5 / 0. Before split_apply2: all 102 / 11 / 0.\n')
bad = [r for r in rows if r['verdict'] != 'sufficient']
if bad:
    w('Units not sufficient:\n'); w('| unit | leaf | source | summary gaps (decided class) | receiver failures |'); w('|---|---|---|---|---|')
    for r in bad:
        w(f"| {r['unit']} | {'yes' if r['leaf'] else 'no'} | {r['source']} | {', '.join(g['gap']+':'+str(g['cls']) for g in r['gaps']) or '—'} | {r.get('n_recv_fail',0)} |")
else:
    w('All 113 units are sufficient.\n')
w('## 2. Effect of the split_apply3 changes (before → after)\n')
w('| unit | before | diagnosis | change (core idea unless stated) | rounds | after |'); w('|---|---|---|---|---|---|')
DX = {
 'U0.4.1.1.1.5.2': ('receiver failure: the weight carries the frame-value index with the idele 1, the count needs it with g; the bridge entries were in the library but unconnected', 'one clause: the factor [Ô^r : gÔ^r] bridges the two, naming the tower law and the two library entries', '1'),
 'U0.5.1.2.3.1.1': ('receiver failure: reciprocity needs tame generators for the modulus, not the chosen γ_P; the tools were in the library but unconnected', 'one sentence: fresh tame generator δ, δ^{−c} at Ā, one k from the tame-inertia lemma on g ↦ (x′(g), x′(g^{−c}))', '1'),
 'U0.5.1.3.2.2.2.2.3': ('G1 (c, missing detail): part (i) is Theorem B at exponent 0, absent from the material; after round 1, receiver failure: the stated Theorem B was not used', 'round 1: Theorem B stated and applied in the core idea; round 2: said to be cited as a known theorem, hypotheses checked, covers every sign ε_i', '2'),
 'U0.5.1.3.2.2.2.2.3.1.1': ('receiver failure: the step must be run on the deep elements with target N_{c⁺} + K_c (relLength_comap), not on the deep constants', 'one parenthesis naming relLength_comap, the target and the lift of the defects to Y', '1'),
 'U0.5.2.1.1.1.1.1.1': ('receiver failure: small-side non-standard vanishing is automatic (gram_map_real); round 1 then showed G1 (a, the cutoff, already named in paper §4.1, §4.6–4.7) and G2 (c, the character cancellation)', 'round 1: one clause on the small side; round 2: clauses on the cutoff and on the piece-by-piece cancellation of ν_E(det q); proof outline corrected to the paper in three places', '2')}
for r in rows:
    if r['source'] == 'rerun after split_apply3':
        dx = DX[r['unit']]
        w(f"| {r['unit']} | {r['prev_verdict']} ({', '.join(r['prev_gaps']) or '—'}) | {dx[0]} | {dx[1]} | {dx[2]} | {r['verdict']} ({', '.join(g['gap']+':'+str(g['cls']) for g in r['gaps']) or '—'}) |")
w('\nRound 1 made three units sufficient. In round 2, U0.5.1.3.2.2.2.2.3 had the Theorem B statement in its material but its receiver rebuilt the points of L instead of citing it, and U0.5.2.1.1.1.1.1.1 passed the original point (small-side vanishing) while a fresh receiver missed the cutoff and the constant, which the earlier receiver had recovered from library entries alone. After round 2 all five are sufficient. Raw outputs of round 1 for these two are in `summarytest/s5/raw/round1/`.\n')
w('## 3. Remaining gaps\n'); w('| | gaps | (a) new concept | (b) hard step | (c) missing detail |'); w('|---|---|---|---|---|')
for name, gs in (('leaves', [g for g in gaps if g['leaf']]), ('non-leaves', [g for g in gaps if not g['leaf']]), ('**all**', gaps)):
    c = collections.Counter(g['cls'] for g in gs); w(f"| {name} | {len(gs)} | {c['a']} | {c['b']} | {c['c']} |")
w('')
for g in gaps:
    w(f"**{g['unit']} {g['gap']}** ({g['cls']}): {g['step']}\n- Fix: {g['fix']}\n")
w('No gaps remain. The proposals of earlier versions of this file were applied: `split_apply2/CHANGES.md` (2 named results, 12 text fixes) and `split_apply3/CHANGES.md` (the gap of U0.5.1.3.2.2.2.2.3, the gaps found in round 1 for U0.5.2.1.1.1.1.1.1, and the four receiver failures); earlier decisions are in `artifacts/<UNIT>/prev/`.\n')
w('## 4. Per-unit index\n'); w('| unit | leaf | verdict | source | gaps |'); w('|---|---|---|---|---|')
for r in rows: w(f"| {r['unit']} | {'yes' if r['leaf'] else 'no'} | {r['verdict']} | {r['source']} | {', '.join(g['gap']+':'+str(g['cls']) for g in r['gaps']) or ''} |")
tail = old[old.index('## Files'):]
tail = tail.replace("  - `prev/`: only for the 7 units rerun after split_apply2, holding the whole earlier folder.",
                    "  - `prev/`: only for the 7 units rerun after split_apply2 and the 5 rerun after split_apply3, holding the whole earlier folder (for U0.5.1.3.2.2.2.2.3, rerun both times, `prev/prev/` is the split_apply2 state).")
tail = tail.replace("  - `decision.json`: only for units with summary gaps,", "  - `decision.json`: only for units with summary gaps in their current result (none now; earlier ones under `prev/`),")
tail = tail.replace("`prompts/`, `raw/`, `run_s3.log`.\n- **Note on the deciders.**",
                    "`prompts/`, `raw/`, `run_s3.log`.\n- `summarytest/s5/` holds the split_apply3 rerun in the same form (`build_s3.py`, `run_s3.py` restricted to the 5 units, `assemble3.py`, `write_summary3.py`; `raw/round1/` and `prompts/round1/` hold round 1 of the two units that needed a second round).\n- **Note on the deciders.**")
assert 'split_apply3' in tail
L.append('\n' + tail)
open(A + '/SUMMARY.md', 'w').write('\n'.join(L).rstrip() + '\n')
