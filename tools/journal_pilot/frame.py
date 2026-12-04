"""Frame and assembly of the journal paper, after paper.py has written out/paper/final.json.

  section introductions (one call per section), §2 setting/notation, §1 introduction + abstract (+ one referee pass and
  revision for §1 and §2), then out/paper/paper.md and out/paper/structure.json (ordered blocks for build_web.py --paper).
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pilot as P  # noqa: E402
import paper as PA  # noqa: E402

OUT = PA.OUT
O, U, PL, ORDER = PA.O, PA.U, PA.PL, PA.ORDER
F = json.loads((OUT / 'final.json').read_text())
LP = P.LP
FRONT = LP[LP.index('<a id="results">'):LP.index('**Which section proves what.**')]
CONV = LP[LP.index('**Standing convention (hermitian spaces).**'):].split('\n\n')[0]
APPD = LP[LP.index('## Appendix D.'):LP.index('## List of theorems') if '## List of theorems' in LP else len(LP)]

COMMON = ('You are the author of a journal paper (Annals level) proving the Riemann Hypothesis; a complete, fully detailed version '
          '(the "Full Proof") exists and the paper points to it for routine details. Plain markdown with Unicode mathematics. '
          'Refer to results by their journal labels. No talk about Lean, the Full Proof\'s production process, or this task.\n\n')


def head(n, k=220):
    return ' '.join(F[n]['text'].split()[:k])


def ok_text(lo, hi):
    return lambda o: isinstance(o.get('text'), str) and lo <= P.words(o['text']) <= hi


def section_intro(s):
    us = [(ss, x['unit']) for ss in s['subsections'] for x in ss['units']]
    body = '\n\n'.join(f"[§{ss['number']} {ss['title']}] {head(u)}" for ss, u in us)
    return P.codex(OUT / 'frame' / f"sec{s['number']}.json",
                   COMMON + f"Write the opening of Section {s['number']} \"{s['title']}\": what the section proves, why the reader needs it "
                   f"(which later result uses it), and the route through its subsections. 150-300 words, no new mathematics, no statement "
                   f"repeated in full. Purpose from the outline: {s['purpose']}\n\n# ARCHITECTURE\n\n{PA.SKELETON}\n\n"
                   f"# THE RESULTS OF THIS SECTION (beginning of each text)\n\n{body}\n\n"
                   'Return a single JSON object in a ```json fenced block: {"text": string}',
                   ok_text(80, 450))['text']


def notation():
    ns = O['notation_section']
    return P.codex(OUT / 'frame' / 'notation.json',
                   COMMON + f"Write Section {ns['number']} \"{ns['title']}\" (about 3000 words, at most 4200): the setting, notation and "
                   'standing conventions used throughout the paper, so that the later sections can use them without restating. Cover the items '
                   'below. Define each object precisely, as in the Full Proof definitions given below (do not change any definition); keep '
                   'specialised local data for the sections that use them. Include the standing convention on hermitian spaces verbatim in substance.\n\n'
                   '# ITEMS (from the outline)\n\n' + PA.NOTATION + '\n\n# STANDING CONVENTION OF THE FULL PROOF\n\n' + CONV +
                   '\n\n# ARCHITECTURE\n\n' + PA.SKELETON + '\n\n# OVERVIEW OF THE FULL PROOF\n\n' + FRONT +
                   '\n\n# FULL PROOF DEFINITIONS (Appendix D)\n\n' + APPD +
                   '\n\nReturn a single JSON object in a ```json fenced block: {"text": string}',
                   ok_text(1500, 4200))['text']


def introduction(nota):
    stm = '\n\n'.join(f"[{PL[n]['label']}, §{PL[n]['sub']}, role {PL[n]['role']}] {head(n, 160)}"
                      for n in ORDER if PL[n]['role'] in ('theorem', 'proposition'))
    return P.codex(OUT / 'frame' / 'intro.json',
                   COMMON + 'Write the abstract (150-250 words) and Section 1, Introduction (about 3000 words, at most 4200): statement of the '
                   'Main Theorem (Theorem 1.1), context, the strategy in a few pages (the reduction and how the inputs combine, with the '
                   'quantities that appear on both sides), the genuinely new ideas, and the organisation of the paper (sections and appendices; '
                   'that a complete, fully detailed version with every step written out — the Full Proof — and a Lean formalisation accompany the paper). '
                   'Every claim must be supported by the overview and the results given below; refer to them by journal label.\n\n'
                   '# PLAN FROM THE OUTLINE\n\n' + '\n'.join('- ' + b for b in O['introduction_plan']) +
                   '\n\nDraft abstract: ' + O['abstract'] + '\n\n# ARCHITECTURE\n\n' + PA.SKELETON +
                   '\n\n# OVERVIEW OF THE FULL PROOF\n\n' + FRONT + '\n\n# MAIN RESULTS OF THE PAPER (beginning of each text)\n\n' + stm +
                   '\n\n# SECTION 2 OF THE PAPER (notation)\n\n' + nota +
                   '\n\nReturn a single JSON object in a ```json fenced block: {"abstract": string, "text": string}',
                   lambda o: ok_text(1500, 4200)(o) and 100 <= P.words(o.get('abstract', '')) <= 300)


def check_and_fix(name, text, sources):
    rep = P.codex(OUT / 'frame' / f'{name}.referee.json',
                  'You are a referee of a top journal. Below is one expository section of a paper (introduction or notation section) and the '
                  'sources it must agree with. List every statement that is wrong, unsupported by the sources, or inconsistent with them '
                  '(a changed definition, a wrong label, a claim the results do not support). Ignore style.\n\n# SECTION\n\n' + text +
                  '\n\n# SOURCES\n\n' + sources +
                  '\n\nReturn a single JSON object in a ```json fenced block: {"verdict": "ACCEPT"|"REVISE", "errors": [{"where": string, "problem": string, "fix": string}]}',
                  lambda o: o.get('verdict') in ('ACCEPT', 'REVISE'))
    if rep['verdict'] == 'ACCEPT' or not rep.get('errors'):
        return text, rep
    fixed = P.codex(OUT / 'frame' / f'{name}.fixed.json',
                    COMMON + 'Apply every correction of the referee report to the section below, changing nothing else. '
                    '\n\n# SECTION\n\n' + text + '\n\n# REPORT\n\n```json\n' + json.dumps(rep, ensure_ascii=False, indent=1) + '\n```\n\n# SOURCES\n\n' + sources +
                    '\n\nReturn a single JSON object in a ```json fenced block: {"text": string}',
                    ok_text(int(P.words(text) * 0.6), int(P.words(text) * 1.4) + 200))['text']
    return fixed, rep


def main():
    with ThreadPoolExecutor(8) as pool:
        intros = dict(zip([s['number'] for s in O['sections']], pool.map(section_intro, O['sections'])))
    nota = notation()
    nota, nrep = check_and_fix('notation', nota, '# OUTLINE ITEMS\n\n' + PA.NOTATION + '\n\n' + CONV + '\n\n' + APPD)
    intro = introduction(nota)
    stm = '\n\n'.join(f"[{PL[n]['label']}] {head(n, 200)}" for n in ORDER if PL[n]['role'] in ('theorem', 'proposition'))
    itext, irep = check_and_fix('intro', intro['text'], FRONT + '\n\n# RESULTS\n\n' + stm)

    blocks = [dict(kind='title', text=O['title']), dict(kind='abstract', text=intro['abstract']),
              dict(kind='h2', id='s1', text='1. Introduction'), dict(kind='prose', text=itext),
              dict(kind='h2', id='s' + O['notation_section']['number'], text=f"{O['notation_section']['number']}. {O['notation_section']['title']}"),
              dict(kind='prose', text=nota)]
    for s in O['sections']:
        blocks += [dict(kind='h2', id=f"s{s['number']}", text=f"{s['number']}. {s['title']}"), dict(kind='prose', text=intros[s['number']])]
        for ss in s['subsections']:
            blocks.append(dict(kind='h3', id=f"s{ss['number']}", text=f"{ss['number']}. {ss['title']}"))
            for x in ss['units']:
                blocks.append(dict(kind='unit', unit=x['unit']))
    for a in O['appendices']:
        blocks.append(dict(kind='h2', id=f"app{a['letter']}", text=f"Appendix {a['letter']}. {a['title']}"))
        for u in a['units']:
            blocks.append(dict(kind='appx', unit=u))
    P.save(OUT / 'structure.json', blocks)

    md = []
    for b in blocks:
        if b['kind'] == 'title':
            md += [f"# {b['text']}", '']
        elif b['kind'] == 'abstract':
            md += ['**Abstract.** ' + b['text'], '']
        elif b['kind'] in ('h2', 'h3'):
            md += [('## ' if b['kind'] == 'h2' else '### ') + b['text'], '']
        elif b['kind'] == 'prose':
            md += [b['text'].strip(), '']
        elif b['kind'] == 'unit':
            md += [F[b['unit']]['text'].strip(), '']
        elif b['kind'] == 'appx':
            md += [f"**Proof of {PL[b['unit']]['label']}.** " + F[b['unit']]['appendix_text'].strip(), '']
    paper = '\n'.join(md)
    (OUT / 'paper.md').write_text(paper)
    stats = {'words': P.words(paper), 'abstract': P.words(intro['abstract']), 'introduction': P.words(itext), 'notation': P.words(nota),
             'section_intros': sum(P.words(t) for t in intros.values()),
             'units': sum(P.words(F[n]['text']) for n in ORDER), 'appendices': sum(P.words(F[n]['appendix_text']) for n in ORDER),
             'accepted_units': sum(F[n]['status'] == 'ACCEPT' for n in ORDER), 'not_accepted': [n for n in ORDER if F[n]['status'] != 'ACCEPT'],
             'notation_referee': nrep.get('verdict'), 'intro_referee': irep.get('verdict')}
    P.save(OUT / 'stats.json', stats)
    print(json.dumps(stats, ensure_ascii=False))


if __name__ == '__main__':
    main()
