"""Summarise results/*.json -> REPORT.md (appends the hand-written notes in NOTES.md if present)."""
import json
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
items = {i['id']: i for i in json.loads((HERE / 'items.json').read_text())} if (HERE / 'items.json').exists() else {}
res = [json.loads(p.read_text()) for p in sorted((HERE / 'results').glob('*.json'))]
skipped = json.loads((HERE / 'skipped.json').read_text()) if (HERE / 'skipped.json').exists() else []
NAMES = {'theorem_eps': 'Unit theorems (precise statement)', 'theorem_body': 'Unit theorems (statement in the section body)',
         'proposition': 'Appendix propositions', 'inline': 'Results proved inside the parent section'}

by = defaultdict(Counter)
for r in res:
    k = 'error' if 'error' in r else ('proved_' + (r.get('by') or '?') if r.get('proved') else 'not_proved')
    by[r['cls']][k] += 1
L = ['# Lean statement-equivalence re-check of the 2026-12-01 corrected statements', '',
     'Each corrected published precise statement was translated back into Lean by gpt-6.2-sol (local Codex CLI, '
     'read-only) without access to the target\'s Lean statement (navigation refuses the target and its helpers; '
     'theorem dependencies are not supplied, only the definitions in its type), with the instruction to translate the '
     'statement as written. The translation was then proved equivalent to the original Lean statement in the original '
     'pipeline\'s trusted fidelity file (`(translation) ↔ v2_original_type`): automatic tactic first, then the Lean '
     'prover. Accepted only when the file compiles locally (Lean v4.35.0, grh-compact) with no error, no sorry and '
     'standard axioms. Failures were classified by a separate auditor.', '',
     f'Items: {len(res)} of {len(items) or len(res)} attempted.', '', '| class | items | proved (auto) | proved (prover) | not proved | error |',
     '|---|---|---|---|---|---|']
for cls in ('theorem_eps', 'theorem_body', 'proposition', 'inline'):
    c = by.get(cls, Counter())
    if not c:
        continue
    L.append(f"| {NAMES[cls]} | {sum(c.values())} | {c['proved_auto']} | {c['proved_prover']} | {c['not_proved']} | {c['error']} |")
L += ['', '## Not proved', '']
for r in res:
    if r.get('proved') or 'error' in r:
        continue
    c = r.get('classification_2') or r.get('classification') or {}
    L += [f"### {r['id']} ({NAMES[r['cls']]}; Lean `{r['lean']}`)", '',
          f"- Verdict: **{c.get('class')}**", f"- Clause: {c.get('clause', '')}", f"- Lean side: {c.get('lean_side', '')}",
          f"- Explanation: {c.get('explanation', '')}", '']
errs = [r for r in res if 'error' in r]
if errs:
    L += ['## Errors (harness)', ''] + [f"- {r['id']}: {r['error'][:300]}" for r in errs] + ['']
if skipped:
    L += ['## Not in scope', ''] + [f'- {s}' for s in skipped] + ['']
if (HERE / 'NOTES.md').exists():
    L += [(HERE / 'NOTES.md').read_text()]
(HERE / 'REPORT.md').write_text('\n'.join(L) + '\n')
print('\n'.join(L[:20]))
