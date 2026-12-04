"""Journal paper architecture: one call over all 113 units with their tiers -> out/outline.json, out/outline.md."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pilot as P
UL = [u for part in ('0', '1', '2', '3', '4') for u in P.units(part)]
U = {u['number']: u for u in UL}
T = {x['number']: x for x in json.loads((P.HERE / 'out' / 'tier_all.json').read_text())['units']}
LP = P.LP
front = LP[LP.index('<a id="results">'):LP.index('**Which section proves what.**')]
listing = '\n\n'.join(f"## {u['number']}. {u['title']} (parent: {u['parent'] or '-'}; Full Proof {P.words(u['text'])} words; tier {T[u['number']]['tier']}, budget {T[u['number']]['budget']}: {T[u['number']]['reason']})\n\n"
                      f"Introduction: {u['intro']}\n\nStatement: {' '.join(u['statement'].split()[:300])}" for u in UL)
prompt = P.P_outline = (P.HERE / 'prompt_outline.md').read_text() + '\n\n# OVERVIEW OF THE FULL PROOF (its front matter)\n\n' + front + '\n\n# ALL UNITS\n\n' + listing
def ok(o):
    seen = [x['unit'] for s in o.get('sections', []) for ss in s.get('subsections', []) for x in ss.get('units', [])]
    seen += [x for a in o.get('appendices', []) for x in a.get('units', [])]
    miss = set(U) - set(seen)
    if miss: print('missing', sorted(miss)[:20], flush=True)
    return not miss
o = P.codex(P.HERE / 'out' / 'outline.json', prompt, ok, effort='high')
md = [f"# {o['title']}", '', '**Abstract.** ' + o['abstract'], '', '## 1. Introduction', ''] + ['- ' + b for b in o['introduction_plan']]
ns = o['notation_section']; md += ['', f"## {ns['number']}. {ns['title']}", ''] + ['- ' + b for b in ns['items']]
for s in o['sections']:
    md += ['', f"## {s['number']}. {s['title']}  (~{s['budget']:,} words)", '', s['purpose'], '']
    for ss in s['subsections']:
        md.append(f"- **{ss['number']} {ss['title']}**")
        for x in ss['units']:
            md.append(f"  - {x['label']} ← Full Proof §{x['unit']} *{U[x['unit']]['title'] if x['unit'] in U else ''}* [{x['role']}; tier {T.get(x['unit'], {}).get('tier', '?')}]" + (f" — {x['note']}" if x.get('note') else ''))
for a in o['appendices']:
    md += ['', f"## Appendix {a['letter']}. {a['title']}", ''] + [f"- Full Proof §{u} *{U[u]['title'] if u in U else ''}*" for u in a['units']]
if o.get('deviations_from_tiers'):
    md += ['', '## Deviations from the tiers', ''] + [f"- §{d['unit']} {d['tier']} → {d['role']}: {d['why']}" for d in o['deviations_from_tiers']]
(P.HERE / 'out' / 'outline.md').write_text('\n'.join(md) + '\n')
print('budget', sum(s['budget'] for s in o['sections']), 'sections', len(o['sections']))
