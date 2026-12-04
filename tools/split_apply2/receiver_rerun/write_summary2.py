"""SUMMARY.md after the split_apply2 rerun: method/coverage text of s3/write_summary.py, counts and tables recomputed
from artifacts/summary_data.json, a before/after section for the rerun units, and the remaining gap."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[3] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json, collections
A = f'{WORK}/artifacts'
D = json.load(open(A + '/summary_data.json')); rows = D['rows']; gaps = D['gaps']
old = open(A + '/SUMMARY.md').read() if False else open(f'{WORK}/split_apply2/backup/rh-work/artifacts/SUMMARY.md').read()
head = old[:old.index('## 1. Verdicts')]
head = head.replace('# Stage ③ receiver check: all 113 live units (2026-11-29)',
                    '# Stage ③ receiver check: all 113 live units (2026-11-29, updated after split_apply2)')
head = head.replace('Read-only on unit state: everything below is a **proposal**; nothing was applied to any run, store, paper or plan.',
                    'The check itself is read-only on unit state. The fixes it proposed (2 named results, 12 missing details) were then applied; see `split_apply2/CHANGES.md`. The 7 units changed there were rerun with the same procedure, models and prompts (`summarytest/s4/`), and their rows below are the rerun. Any gap listed in §3 is a **proposal** only.')
head = head.replace('- **U0.3.3.3.1.3.1**', '- **Rerun after split_apply2** (7 units): U0.3.3.3.1.3.1.1, U0.5.3.1.7.1, U0.4.1.1.1, U0.4.1.1.1.5.4, U0.5.1.3.2.1, U0.5.1.3.2.2.2.2.3, U0.5.4.1.1.1.1. Their earlier result is kept in `artifacts/<UNIT>/prev/`.\n- **U0.3.3.3.1.3.1**')
L = [head.rstrip() + '\n']; w = L.append
part = lambda leaf: [r for r in rows if r['leaf'] == leaf]
def cnt(rs):
    c = collections.Counter(r['verdict'] for r in rs); return c['sufficient'], c['partial'], c['insufficient']
w('## 1. Verdicts\n'); w('| | units | sufficient | partial | insufficient |'); w('|---|---|---|---|---|')
for name, rs in (('leaves', part(True)), ('non-leaves', part(False)), ('**all**', rows)):
    s, p, i = cnt(rs); w(f'| {name} | {len(rs)} | {s} | {p} | {i} |')
w('\nBefore split_apply2: leaves 52 / 5 / 0, non-leaves 50 / 6 / 0, all 102 / 11 / 0.\n')
w('Partial units, and why:\n'); w('| unit | leaf | source | summary gaps (decided class) | receiver failures |'); w('|---|---|---|---|---|')
for r in rows:
    if r['verdict'] != 'sufficient':
        w(f"| {r['unit']} | {'yes' if r['leaf'] else 'no'} | {r['source']} | {', '.join(g['gap']+':'+str(g['cls']) for g in r['gaps']) or '—'} | {r.get('n_recv_fail',0)} |")
w('\nFour partial units have only receiver failures: the judge found the missing step in the material but the receiver did not use it. They are U0.4.1.1.1.5.2 and U0.5.1.2.3.1.1 (earlier rerun), U0.5.1.3.2.2.2.2.3.1.1 and U0.5.2.1.1.1.1.1.1. No text change is proposed for them.\n')
w('## 2. Effect of the split_apply2 changes (before → after)\n'); w('| unit | before | after |'); w('|---|---|---|')
for r in rows:
    if r['source'] == 'rerun after split_apply2':
        w(f"| {r['unit']} | {r['prev_verdict']} ({', '.join(r['prev_gaps']) or '—'}) | {r['verdict']} ({', '.join(g['gap']+':'+str(g['cls']) for g in r['gaps']) or '—'}) |")
w('\nAll 14 earlier gaps are gone. Six of the seven rerun units are now sufficient. U0.5.1.3.2.2.2.2.3 is still partial, with one **new** gap: its two earlier gaps (walk data, standard exponents) did not recur, but the rerun judge found that part (i), the case of non-positive low jumps, rests on the rank-free cup bound at large weights, which is not in the receiver\'s material.\n')
w('## 3. Remaining gaps (proposals only)\n'); w('| | gaps | (a) new concept | (b) hard step | (c) missing detail |'); w('|---|---|---|---|---|')
for name, gs in (('leaves', [g for g in gaps if g['leaf']]), ('non-leaves', [g for g in gaps if not g['leaf']]), ('**all**', gaps)):
    c = collections.Counter(g['cls'] for g in gs); w(f"| {name} | {len(gs)} | {c['a']} | {c['b']} | {c['c']} |")
w('')
for g in gaps:
    ls = g['lean_size'] or {}; sz = ls.get('excl_region_lines', ls.get('own_layer_lines'))
    w(f"**{g['unit']} {g['gap']}** (leaf: {g['leaf']}; judges Opus {g['opus']} / Sonnet {g['sonnet']}; Lean size {sz}; {g.get('run','')}).")
    w(f"- Step: {g['step']}"); w(f"- Fix: {g['fix']}\n")
w('The proposals of the earlier version of this file (§3–4 there: 2 named results, 12 text fixes) were applied; their text is in `split_apply2/CHANGES.md`, and the decisions are in `artifacts/<UNIT>/prev/decision.json`.\n')
w('## 4. Per-unit index\n'); w('| unit | leaf | verdict | source | gaps |'); w('|---|---|---|---|---|')
for r in rows: w(f"| {r['unit']} | {'yes' if r['leaf'] else 'no'} | {r['verdict']} | {r['source']} | {', '.join(g['gap']+':'+str(g['cls']) for g in r['gaps']) or ''} |")
w('\n## Files\n')
w('- `artifacts/<UNIT>/` contains:')
w('  - `summary.md`: the agent\'s statement, precise statement, core idea, children and proof outline (the current text);')
w('  - `receiver_sketch.md`;'); w('  - `judge.md`: the verdict and the adequacy note;')
w('  - `decision.json`: only for units with summary gaps, holding both judges\' outputs, the Lean size and the decision;')
w('  - `previous/`: only for units changed in split_apply, with their earlier result and decision;')
w('  - `prev/`: only for the 7 units rerun after split_apply2, holding the whole earlier folder.')
w('- `artifacts/summary_data.json` holds the machine-readable rows and gaps (rerun rows also carry `prev_verdict` and `prev_gaps`).')
w('- `summarytest/s3/` holds the scripts and raw outputs of the main run (`build_s3.py`, `run_s3.py`, `assemble.py`, `write_summary.py`; prompts `prompt_s3_*.md`; `prompts/`, `raw/`, `run_s3.log`).')
w('- `summarytest/s4/` holds the split_apply2 rerun: copies of `build_s3.py` and `run_s3.py` restricted to the 7 units, the same prompts, `assemble2.py`, `write_summary2.py`, `prompts/`, `raw/`, `run_s3.log`.')
w('- **Note on the deciders.** In the first pass of the main run, a thread-safety bug in the Lean-size lookup gave 4 gaps an error instead of a size, and steps without their own declaration got no size at all. Those 9 deciders were rerun with correct sizes. All 9 decisions were unchanged. The old outputs are in `s3/raw/superseded/`.')
open(A + '/SUMMARY.md', 'w').write('\n'.join(L) + '\n')
