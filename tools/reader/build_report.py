#!/usr/bin/env python3
"""REPORT.md for the reader deliverables: word counts (Lean / long paper main + appendix / explainer / guide, per
depth), coverage (every passed unit in explainer en+zh and tree; zh alignment), card re-fix results, residual
checker issues. No model calls. Words = whitespace tokens (same measure as the long paper); zh = CJK characters."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json, os, re, sys, glob, time
sys.path.insert(0, f'{WORK}/reader/lib')
import rcommon as R

RD = R.READER
D = R.load()
info, tree, cards = D['info'], D['tree'], D['cards']

# long paper words per unit (main text split at unit anchors), appendix
lp = open(f'{R.LONGPAPER}/long_paper.md').read()
main, _, rest = lp.partition('\n## Appendix A.')
appA, _, appD = rest.partition('\n## Appendix D.')
lp_unit = {}
parts = re.split(r'<a id="(u-[^"]+)"></a>', main)
anc2u = {v['anchor']: u for u, v in D['L']['units'].items()}
for k in range(1, len(parts), 2):
    u = anc2u.get(parts[k])
    if u:
        lp_unit[u] = lp_unit.get(u, 0) + R.words(parts[k + 1])
lp_main, lp_appA, lp_appD = R.words(main), R.words(appA), R.words(appD)
lean_files = glob.glob(f'{R.LEAN_PROJECT}/src/**/*.lean', recursive=True)
lean_lines = sum(sum(1 for _ in open(f)) for f in lean_files)
lean_words = sum(len(open(f).read().split()) for f in lean_files)

# explainer
cov = json.load(open(f'{RD}/explainer/coverage.json'))
ex_units = {}
for u in D['order']:
    p = f'{RD}/explainer/units/{u}.json'
    if os.path.exists(p):
        ex_units[u] = json.load(open(p))
ex_w = {u: sum(R.words(p['text']) for p in r.get('en') or []) for u, r in ex_units.items()}
ex_zh = {u: sum(R.cjk_chars(p['text']) for p in r.get('zh') or []) for u, r in ex_units.items()}
g = json.load(open(f'{RD}/guide/guide.json')) if os.path.exists(f'{RD}/guide/guide.json') else {}
g_w = sum(R.words(p['text']) for s in (g.get('en') or {}).get('sections', []) for p in s['paragraphs'])
g_zh = sum(R.cjk_chars(p['text']) for s in (g.get('zh') or {}).get('sections', []) for p in s['paragraphs'])
g_units = sorted({u for s in (g.get('en') or {}).get('sections', []) for p in s['paragraphs'] for u in p.get('units') or []}, key=R.skey)
ts = json.load(open(f'{RD}/tree/tree_stats.json'))

by_d = {}
for u in D['order']:
    d = info[u]['depth']
    x = by_d.setdefault(d, dict(units=0, passed=0, lp=0, ex=0, zh=0))
    x['units'] += 1
    x['passed'] += u in cards
    x['lp'] += lp_unit.get(u, 0)
    x['ex'] += ex_w.get(u, 0)
    x['zh'] += ex_zh.get(u, 0)
ex_total = sum(ex_w.values())
zh_total = sum(ex_zh.values())

# cards re-fix
refix = [(u, c['_meta']) for u, c in sorted(cards.items(), key=lambda x: R.skey(x[0])) if c['_meta'].get('refix')]
clean = [u for u, m in refix if not m.get('final_flagged') and not m.get('dropped') and not m.get('contested')]
costs = sum(r.get('en_cost', 0) + r.get('zh_cost', 0) for r in ex_units.values()) + (g.get('en_cost') or 0)
resid = {u: r.get('residual_issues') for u, r in ex_units.items() if r.get('residual_issues')}
revised = sum(bool(r.get('revised')) for r in ex_units.values())

L = ['# Reader deliverables — report', '', f'Built {time.strftime("%Y-%m-%d %H:%M")} by build_report.py. Words = whitespace tokens (the long paper\'s measure); Chinese = CJK characters.', '',
     '## Files', '',
     '- explainer/explainer.html (zh/en toggle), explainer.en.md, explainer.zh.md, coverage.json; per-unit sources units/<U>.json; build: build_explainer.py (Opus write→check→revise→recheck→translate, cached by input sha256) then assemble.py',
     '- guide/guide.html, guide.en.md, guide.zh.md, guide.json; build: build_guide.py',
     '- tree/tree.html (single file, no network; data embedded), tree.js, tree.css; build: build_tree.py (no model calls)',
     '- cards: refix_cards.py (second revision of still-flagged cards; previous versions in cards_prev/)',
     '- Rebuild after new units pass: build_cards.py → refix_cards.py → explainer/build_explainer.py → explainer/assemble.py → guide/build_guide.py → tree/build_tree.py → build_report.py (each step only redoes changed units).', '',
     '## Word counts', '',
     '| text | words (en) | zh chars | ratio to long-paper main text |', '|---|---|---|---|',
     f'| Lean source (compact target, src/*.lean) | {lean_words:,} ({lean_lines:,} lines, {len(lean_files)} files) | | {lean_words / lp_main:.2f} |',
     f'| Long paper, main text | {lp_main:,} | | 1.00 |',
     f'| Long paper, appendix A (library results) | {lp_appA:,} | | {lp_appA / lp_main:.2f} |',
     f'| Long paper, appendix D (definitions) | {lp_appD:,} | | {lp_appD / lp_main:.2f} |',
     f'| Explainer | {ex_total:,} | {zh_total:,} | {ex_total / lp_main:.1%} |',
     f'| Guide (model-written parts, excl. the fixed "how to read" section) | {g_w:,} | {g_zh:,} | {g_w / lp_main:.2%} |', '',
     f'The long paper\'s own STATUS.md (assemble_final.py, headings/contents excluded) gives main text 327,577 words; against that the explainer is {ex_total / 327577:.1%}. Chinese counts are CJK characters only (formulas and Latin names excluded), so they understate length.', '',
     f'Explainer vs whole long paper (main + appendices): {ex_total / (lp_main + lp_appA + lp_appD):.1%}. Target was 10–20% of the main text.', '',
     '### Per depth (depth 0 = Main Theorem)', '',
     '| depth | units | passed | long-paper main words | explainer words | ratio | explainer zh chars |', '|---|---|---|---|---|---|---|']
for d in sorted(by_d):
    x = by_d[d]
    L.append(f'| {d} | {x["units"]} | {x["passed"]} | {x["lp"]:,} | {x["ex"]:,} | {x["ex"] / x["lp"]:.1%} | {x["zh"]:,} |' if x['lp'] else
             f'| {d} | {x["units"]} | {x["passed"]} | {x["lp"]:,} | {x["ex"]:,} | – | {x["zh"]:,} |')
L += ['', f'Tree depth: {max(by_d)} levels below the Main Theorem (deepest unit at depth {max(by_d)}); with the appendix as one more layer, {max(by_d) + 1}.',
      f'Node compression: {41089:,} declarations in the compact dependency graph → {ts["nodes"]} explanation-tree nodes ({ts["nodes"] - ts["pending"]} with cards).', '',
      '## Coverage', '',
      f'- Passed units with cards: {len(cards)}; in explainer (en): {len(ex_w and [u for u in ex_w if ex_w[u]])}; omitted: {cov.get("omitted") or "none"}',
      f'- Chinese: missing {cov.get("missing_zh") or "none"}; paragraph/kind misaligned: {cov.get("misaligned") or "none"} (checked by program: same paragraph count and kinds, same data-unit tags)',
      f'- Placeholders (not yet passed, shown as pending in explainer and tree): {cov.get("pending")}',
      f'- Tree: {ts["nodes"]} nodes, {ts["with_zh"]} with Chinese cards, {ts["pending"]} pending',
      f'- Guide: paragraphs cite {len(g_units)} sections: {", ".join(g_units)}',
      '- Known results cited as sections in the long paper (not units, not in the tree as nodes): ' + ', '.join(f'{u} ({v["label"]})' for u, v in D['known_sections'].items()), '',
      '## Cards: second revision of still-flagged cards', '',
      f'- Cards flagged after the first revision: {len(refix)}; clean after the second revision + recheck: {len(clean)}',
      '- Fields left out (still unsupported after two revisions): ' + ('; '.join(f'{u}: {m["dropped"]}' for u, m in refix if m.get('dropped')) or 'none'),
      '- Contested (an unchanged field, supported in the earlier check, flagged by the third check; kept): ' + ('; '.join(f'{u}: {m["contested"]}' for u, m in refix if m.get('contested')) or 'none'),
      '- Other residual flags: ' + ('; '.join(f'{u}: {[f for f in m["final_flagged"] if f not in (m.get("contested") or [])]}' for u, m in refix if [f for f in m["final_flagged"] if f not in (m.get("contested") or [])]) or 'none'), '',
      '## Explainer / guide checking', '',
      f'- Explainer sections revised after the sentence-level check: {revised}/{len(ex_units)}; residual issues after the recheck: {sum(len(v) for v in resid.values())} in {len(resid)} sections',
      f'- Explainer sections that needed a second revision (issues left after the first recheck): {sum(1 for r in ex_units.values() if r.get("check3"))}; checker-suggested replacements applied verbatim after the third check: {sum(sum(1 for x in r.get("applied_fixes") or [] if x.get("applied")) for r in ex_units.values())} (in {", ".join(u for u, r in ex_units.items() if any(x.get("applied") for x in r.get("applied_fixes") or []))})',
      f'- Guide: revised {g.get("revised")}; checker-suggested replacements applied after the recheck: {sum(1 for x in g.get("applied_fixes") or [] if x.get("applied"))}; residual issues {len(g.get("residual_issues") or [])}',
      f'- Model cost (explainer + guide): ${costs:.2f}', '']
if resid:
    L += ['### Residual explainer issues (recheck)', '']
    for u, iss in resid.items():
        for x in iss:
            L.append(f'- {u} p{x.get("paragraph")}: {str(x.get("problem"))[:260]}')
    L.append('')
if g.get('residual_issues'):
    L += ['### Residual guide issues', ''] + [f'- s{x.get("section")} p{x.get("paragraph")}: {str(x.get("problem"))[:260]}' for x in g['residual_issues']] + ['']
L += ['## Remaining issues', '',
      '- 4 units still in Lean appear as pending placeholders (parent card\'s role line only); rerun the pipeline listed under Files when they pass — their parents\' sections are rewritten automatically because the writer input lists subsections.',
      '- Checks are model-vs-sources (cards and their evidence quotes), not a re-check against the full unit papers; the explainer is only as faithful as the cards (cards: 3 fields left out, 7 contested fields kept, see above).',
      '- Checker-suggested replacements applied verbatim after the last check were not themselves rechecked.',
      '- Chinese: structure/tag alignment is checked by program; translation fidelity is not model-checked. Chinese titles come from one batched translation (lib/titles_zh.json).',
      '- Some explainer references use section-local labels from the long paper (e.g. Proposition 0c, Lemma 3.1.1a) that have no § link; only §-numbers are linked.',
      '- Lean locations are shown as src/<file>:<line> text; pass --lean-base to build_tree.py once the product repo URL exists. Links to the long paper are relative (../../longpaper/long_paper.html); site build should override --longpaper-url.',
      '- Explainer length is 16% of the main text overall but 25–38% at depths 0–2 (the top levels carry the overview).',
      '- The 3 known-result sections of the long paper (Theorem 2, 4.2, 5.1.2.1) are not tree nodes; known results appear as leaf chips from each card\'s known_results_used.', '']
open(f'{RD}/REPORT.md', 'w').write('\n'.join(L) + '\n')
print('\n'.join(L[:40]))
