"""One tier call over all 113 theorems (global, consistent): out/tier_all.json. Same prompt as the pilot, whole-proof target."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pilot as P

UL = [u for part in ('0', '1', '2', '3', '4') for u in P.units(part)]
U = {u['number']: u for u in UL}
prompt = P.P['tier'].replace(
    'Below are all units (theorems) of one part of the proof',
    'Below are ALL units (theorems) of the proof').replace(
    'so this part (85k words of Full Proof main text) should come to roughly 12k-20k words.',
    'so the budgets of all units together should come to roughly 60k-90k words.')
listing = '\n\n'.join(f"## {u['number']}. {u['title']} (parent: {u['parent'] or '-'}; Full Proof {P.words(u['text'])} words)\n\n"
                      f"Introduction: {u['intro']}\n\nStatement: {' '.join(u['statement'].split()[:350])}" for u in UL)
print('units', len(UL), 'prompt words', P.words(prompt + listing), flush=True)
t = P.codex(P.HERE / 'out' / 'tier_all.json', prompt + '\n\n# UNITS\n\n' + listing,
            lambda o: {x['number'] for x in o.get('units', [])} == set(U))
T = t['units']
print({k: sum(x['tier'] == k for x in T) for k in ('KEY', 'TECHNICAL', 'ROUTINE')}, 'budget', sum(x['budget'] for x in T))
