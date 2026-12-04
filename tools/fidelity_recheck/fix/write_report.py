"""outcomes/*.json -> ../STATEMENT_FIXES.md (summary at the top, then per item)."""
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
RC = HERE.parent
outs = {p.stem: json.loads(p.read_text()) for p in sorted((HERE / 'outcomes').glob('*.json'))}
fixes = {k: v for k, v in outs.items() if not k.startswith('RERUN__')}
reruns = {k[7:]: v for k, v in outs.items() if k.startswith('RERUN__')}
extra = (HERE / 'extra.md').read_text() if (HERE / 'extra.md').exists() else ''
SPUR = {'U0.4.1.1.1.5', 'P__Filling.sum_norm_amplitudeSum_le'}

c = Counter(v['outcome'] for v in fixes.values())
L = ['# Statement fixes after the fidelity re-check (2026-12-02)', '',
     '## Summary', '',
     f"- In scope: {len(fixes)} items with verdict prose_mismatch/both (spurious ones excluded).",
     f"- Fixed, verified and applied: **{c['applied']}**.",
     f"- Generalisation skipped because the proof text covers only the narrow case: {c['skip_narrow_proof']}.",
     f"- Fixer found the English already matches Lean (re-run blind): {sum(v for k, v in c.items() if k.startswith('no_change'))} "
     f"({c['no_change_needed_rerun_passed']} passed on re-run).",
     f"- Fix proposed but not verified in two rounds (not applied): {c['fix_not_verified']}; errors: {c['error']}.",
     f"- Spurious/unclear items re-run blind with no text change: {len(reruns)} "
     f"({sum(1 for v in reruns.values() if v['outcome'] == 'rerun_passed')} passed).", '',
     'Method: a fixer (gpt-6.2-sol, read-only) proposed the smallest edit making the English say what the Lean statement '
     'says, plus the same edit at every restatement. The new primary wording was then checked with recheck.py (blind '
     'back-translation, equivalence proof against the original Lean type, compiled locally: no error, no sorry, standard '
     'axioms). Only passing fixes were written to split_apply10/corrections (backups `*.bak-statementfix-20261202`; '
     'a `.ABSENT` marker means the corrections file did not exist before). Up to two fixer rounds per item.', '']
if extra:
    L += [extra, '']
L += ['## Items', '']
for k, v in sorted(fixes.items()):
    L += [f"### {k} — {v['outcome']}", '', f"Lean: `{v['lean']}`", '']
    for r in v.get('rounds', []):
        p = r['proposal']
        L += [f"Round {r['round']}: decision **{p.get('decision')}** ({p.get('direction')}). {p.get('reason', '')}", '']
        if p.get('clause_before'):
            L += [f"- Before: {p['clause_before']}", f"- After: {p.get('clause_after', '')}"]
        vf = r.get('verify')
        if vf:
            if vf.get('ok'):
                L += [f"- Verified: proved equivalent ({vf.get('by')}), check `{vf.get('result_id')}`."]
            else:
                a = vf.get('auditor') or {}
                L += [f"- Not verified at stage {vf.get('stage')}: {(vf.get('errors') or [''])[0] if vf.get('errors') else ''}"
                      f"{a.get('class', '')} — {a.get('clause', '')} {a.get('explanation', '')}"]
        if r.get('rerun'):
            rr = r['rerun']
            L += [f"- Blind re-run of the unchanged wording: {'passed' if rr.get('proved') else 'failed'}"
                  + ('' if rr.get('proved') else f" ({(rr.get('auditor') or {}).get('class')}: {(rr.get('auditor') or {}).get('explanation', '')})")]
        if r.get('written'):
            L += ['- Files: ' + ', '.join(f"`{Path(w).relative_to(RC.parent)}`" for w in r['written'])]
        L += ['']
    if v.get('outcome') == 'applied':
        L += ['<details><summary>Full primary statement before / after</summary>', '', '**Before.** ' + v['english_before'], '',
              '**After.** ' + v.get('english_after', ''), '', '</details>', '']
    if v.get('error'):
        L += [f"Error: {v['error'][:300]}", '']
L += ['## Blind re-runs without text change', '']
for k, v in sorted(reruns.items()):
    a = v.get('auditor') or {}
    L += [f"- {k}{' (judged spurious)' if k in SPUR else ' (verdict was unclear)'}: **{v['outcome']}**"
          + ('' if v['outcome'] == 'rerun_passed' else f" — {a.get('class')}: {a.get('clause', '')} {a.get('explanation', '')}")]
(RC / 'STATEMENT_FIXES.md').write_text('\n'.join(L) + '\n')
print(Counter(v['outcome'] for v in outs.values()))
