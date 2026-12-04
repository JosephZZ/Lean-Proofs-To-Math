"""Assemble the no-lemma run: results.json, cost, REPORT.md. Read-only on everything outside this dir."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json, os, glob, collections, time
OUT = f'{WORK}/summarytest_nolemma'
U = json.load(open(OUT + '/units.json'))
todo = {m['unit']: m for m in U['todo']}
old = {r['unit']: r for r in json.load(open(f'{WORK}/artifacts/summary_data.json'))['rows']}
cost = 0.0; ncalls = 0; per_model = collections.Counter()
for f in glob.glob(OUT + '/raw/*.json'):
    if f.endswith('.result.json'): continue
    d = json.load(open(f)); c = d.get('total_cost_usd') or 0; cost += c; ncalls += 1
    for m, v in (d.get('modelUsage') or {}).items(): per_model[m] += v.get('costUSD', 0)
rows = []; misses = []; missing = []
for u in U['live']:
    p = f'{OUT}/raw/{u}.result.json'
    if not os.path.exists(p): missing.append(u); continue
    r = json.load(open(p)); j = r['judge']; v = j.get('verdict', '?')
    ms = j.get('missing_substantive') or []
    dec = {g['gap']: g for g in r['gaps']}
    gi = 0; items = []
    for m in ms:
        cls = None
        if m.get('cause') == 'summary_gap':
            gi += 1; g = dec.get(f'G{gi}', {}); cls = (g.get('decision') or {}).get('class')
            m = dict(m, decider=g.get('decision') or {}, judges=[(g.get('judge_opus') or {}).get('class'), (g.get('judge_sonnet') or {}).get('class')])
        items.append(dict(m, decider_class=cls))
        is_miss = m.get('lemma_kind') == 'substantive' or cls == 'a'
        if is_miss:
            misses.append(dict(unit=u, lemma=m.get('appendix_lemma'), lemma_kind=m.get('lemma_kind'), cause=m.get('cause'),
                               decider_class=cls, step=m.get('step'), why=m.get('lemma_why') or m.get('why_substantive'),
                               decider_statement=(m.get('decider') or {}).get('statement') if cls else None))
    o = old.get(u, {})
    rows.append(dict(unit=u, leaf=todo[u]['leaf'], n_children=todo[u]['n_children'], n_appendix=todo[u].get('n_appendix'),
                     n_lib_theorems=todo[u].get('n_lib_theorems'), old=o.get('verdict'), new=v, missing=items,
                     confidence=(r['receiver'] or {}).get('confidence'), route_match=j.get('route_match'), comment=j.get('comment')))
json.dump(dict(rows=rows, misses=misses, missing_units=missing, cost_usd=cost, calls=ncalls, per_model=per_model), open(OUT + '/results.json', 'w'), ensure_ascii=False, indent=1)
C = collections.Counter(r['new'] for r in rows)
start = int(open(OUT + '/start.ts').read()); end = int(open(OUT + '/end.ts').read()) if os.path.exists(OUT + '/end.ts') else int(time.time())
def cnt(sel): c = collections.Counter(r['new'] for r in rows if sel(r)); return c['sufficient'], c['partial'], c['insufficient']
L = []
L.append('# Stage ③ receiver check, no-lemma condition (all 113 units)\n')
L.append('Report only: no paper, site, thesis, card or unit state was changed; nothing committed. The old run (`summarytest/`, `artifacts/SUMMARY.md`) is untouched.\n')
L.append('## What changed against the old run\n')
L.append('- **Material** (only change): the receiver saw statement, precise statement, core idea (current, after split_apply/2/3), child units\' and cited existing units\' precise statements, and definitions. The whole "Library: known results and appendix lemmas" section was removed (no appendix lemmas, no hand-picked known results). Built by `build_nl.py` (copy of `summarytest/s5/build_s3.py`, same unit set and loaders, unit state read live from `runs/TR2|TR3`).')
L.append('- **Receiver prompt** (`prompt_receiver.md`): the library sentence replaced by "You may freely use Mathlib and standard results from the literature that a post-qualifying PhD student would know or could look up, citing them by name."; step citations "by bracketed name or standard result by name".')
L.append('- **Judge** (`prompt_judge.md`, = s5 judge prompt): additionally sees the unit\'s library (known results + appendix lemmas) marked "NOT shown to the receiver", and for each missing substantive step names the corresponding appendix lemma and says routine / substantive.')
L.append('- **Procedure** (`run_nl.py`, = s5 `run_s3.py`): receiver Claude Sonnet 5.5 (medium) → judge Claude Opus 5.5 (high); for each summary gap two judges (Opus + Sonnet, high) classify a/b/c, one Opus decider (with Lean size from `thick.py`) decides (METHOD.md §3.2.3 simplified). Concurrency 40 instead of 6.')
L.append('- **Naming-test miss** (below): confirmed = the judge called the corresponding appendix lemma substantive and the decider put the gap in class a (new concept); contested = only one of the two.\n')
L.append(f'Wall time {(end-start)/60:.0f} min; {ncalls} model calls; cost ≈ ${cost:.0f} (list price, from the CLI\'s total_cost_usd).\n')
L.append('**Caveats.** One receiver sample per unit (Sonnet is noisy; the old run also had a single sample, 35 of its non-leaf rows from the first run on truncated material). Several core ideas (notably those edited in split_apply2/3) cite library entries by bracketed Lean name; in this condition those names arrive without their statements. Many "appendix lemmas" flagged here are results proved in another unit and imported as a black box; for those the natural fix is a cited existing unit / named proposition rather than a new child.\n')
if missing: L.append(f'**Units without result:** {", ".join(missing)}\n')
L.append('## 1. Verdicts\n')
L.append('| | units | sufficient | partial | insufficient |\n|---|---|---|---|---|')
for name, sel in (('leaves', lambda r: r['leaf']), ('non-leaves', lambda r: not r['leaf']), ('**all**', lambda r: True)):
    s, p, i = cnt(sel); L.append(f'| {name} | {s+p+i} | {s} | {p} | {i} |')
L.append('\nOld run (with library): 113 / 0 / 0.\n')
L.append('## 2. Naming-test misses\n')
strict = [m for m in misses if m['lemma_kind'] == 'substantive' and m['decider_class'] == 'a']
loose = [m for m in misses if m not in strict]
L.append(f'**Confirmed** (comparison judge: the step is an appendix lemma that is substantive, AND the two-judge + decider stage put the gap in class a, new concept): {len(strict)} steps in {len({m["unit"] for m in strict})} units.\n')
L.append(f'**Contested** (only one of the two signals): {len(loose)} steps. Mostly the judge called the lemma substantive but the decider chose class c (missing detail: state the result / its precise statement in the core idea or as a cited proposition), very often because the lemma is a result proved in another unit and used here as a black box; a few are class a with a routine or no lemma (the idea is a choice or construction in the main text).\n')
for title, lst in (('Confirmed', strict), ('Contested', loose)):
    L.append(f'### {title}\n')
    if not lst: L.append('None.\n'); continue
    L.append('| unit | appendix lemma | judge: lemma kind | cause | decider class | why |\n|---|---|---|---|---|---|')
    for m in lst:
        L.append(f"| {m['unit']} | {m['lemma'] or '—'} | {m['lemma_kind'] or '—'} | {m['cause']} | {m['decider_class'] or '—'} | {(m['why'] or '').replace('|','/')} |")
    L.append('')
L.append('## 3. Flips against the old run\n')
fl = [r for r in rows if r['new'] != r['old']]
L.append(f'{len(fl)} of {len(rows)} units changed verdict: ' + (', '.join(f"{r['unit']} ({r['old']} → {r['new']})" for r in fl) or 'none') + '.\n')
L.append('## 4. Missing substantive steps of non-sufficient units\n')
for r in rows:
    if r['new'] == 'sufficient' and not r['missing']: continue
    L.append(f"### {r['unit']} — {r['new']}\n")
    L.append(f"Route: {r['route_match']}\n")
    for m in r['missing']:
        L.append(f"- {m.get('step')} [{m.get('where_in_outline')}; cause {m.get('cause')}; lemma {m.get('appendix_lemma') or '—'} ({m.get('lemma_kind') or '—'}); decider {m.get('decider_class') or '—'}] {m.get('lemma_why') or ''}")
    L.append('')
L.append('## 5. Per-unit table\n')
L.append('| unit | leaf | children | appendix lemmas removed | known results removed | old | new | missing steps (lemma: kind; decider) |\n|---|---|---|---|---|---|---|---|')
for r in rows:
    ms = '; '.join(f"{m.get('appendix_lemma') or 'no lemma'}: {m.get('lemma_kind') or '—'}" + (f"; {m['decider_class']}" if m.get('decider_class') else '') + f" ({m.get('cause')})" for m in r['missing']) or '—'
    L.append(f"| {r['unit']} | {'y' if r['leaf'] else ''} | {r['n_children']} | {r['n_appendix']} | {r['n_lib_theorems']} | {r['old']} | {'**'+r['new']+'**' if r['new']!=r['old'] else r['new']} | {ms.replace('|','/')} |")
L.append('\nRaw outputs: `raw/<UNIT>.result.json` (receiver, judge, gap decisions); prompts in `prompts/`; machine-readable summary `results.json`.')
open(OUT + '/REPORT.md', 'w').write('\n'.join(L) + '\n')
print(dict(C), 'misses', len(misses), 'strict', len(strict), 'missing', len(missing), 'cost', round(cost, 1), 'min', round((end - start) / 60))
