"""Published English for every definition of the pilot cone.

Per item (cone minus instances and structure projections):
  - Appendix D entry of long_paper.md (by its `*Lean: `name`.*` tag), if any;
  - inline definitions in the sections: the correspondence tables (human <-> Lean pairs in runs/TR*/units/*/state.json)
    say which units name the object and how; the paragraphs of those sections that mention the human notation are
    given to an extractor (gpt-6.2-sol) that copies the defining passage(s) verbatim (checked as substrings);
  - otherwise the item is unpublished; it keeps the human names the correspondence tables give, if any.
Output: english.json {name: {cat, appendix_d, inline: [{unit, text}], human_names: [...], status}}
"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[3] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, f'{WORK}/journal_pilot')
from pilot import codex  # noqa: E402

LP = Path(f'{WORK}/longpaper/long_paper.md').read_text()
LABELS = json.loads(Path(f'{WORK}/longpaper/labels.json').read_text())['units']
INFO = {x['name']: x for x in json.loads((HERE / 'info.json').read_text())}
CORR = json.loads((HERE / 'corr.json').read_text())
CONE = {l.split('\t')[0]: l.split('\t') for l in (HERE / 'cone.tsv').read_text().splitlines()}

MAIN = LP[:LP.index('## Appendix A.')]
APPD = LP[LP.index('## Appendix D.'):LP.index('## List of theorems')]

# unit sections
_anchors = [(m.start(), m.group(1)) for m in re.finditer(r'<a id="(u-[^"]+)"></a>', MAIN)]
SECTION = {}
for i, (pos, anc) in enumerate(_anchors):
    end = _anchors[i + 1][0] if i + 1 < len(_anchors) else len(MAIN)
    SECTION[anc] = MAIN[pos:end]
UNIT_ANCHOR = {u: v['anchor'] for u, v in LABELS.items()}

APPENDIX_D = {}
for m in re.finditer(r'<a id="(d-[^"]+)"></a>(\*\*Definition [^*]+\*\*.*?)\*Lean: `([^`]+)`\.\*', APPD):
    APPENDIX_D.setdefault(m.group(3), m.group(2).strip())

EXTRACT = '''You extract, verbatim, the passages of a published mathematical text that DEFINE one notion.
The notion is the human-language counterpart of a Lean definition; the correspondence tables give the human names
and notation used for it. Below are paragraphs from the sections that use the notion.
Copy every passage that defines the notion (or states what it is: "Let ρ(g) := ...", "the letter matrix g_s is ...",
"twisting data consist of ..."). Copy exactly, character for character, one or a few consecutive sentences each;
do not paraphrase, do not merge passages from different paragraphs. Passages that only USE the notion do not count.
If several sections define it differently, copy each version. At most 4 passages.
Return only JSON: {"passages": [{"unit": "<unit id from the paragraph header>", "text": "<verbatim>"}], "note": "..."}
'''


GENERIC = {'the', 'and', 'with', 'details', 'lean-level', 'action', 'depth', 'formula', 'number', 'inverse', 'negative',
           'isometry', 'congruence', 'exponent', 'proposition', 'commutative', 'twisting', 'hyperbolic', 'adelic'}


def tokens(human):
    toks = set()
    for h in human:
        for t in re.split(r'[,;]\s*|\s+and\s+', h):
            t = t.strip(' .()')
            if 3 <= len(t) <= 40 and (' ' in t or not t.isascii() or re.search(r'[_^(]', t)):
                toks.add(t)
        for t in re.findall(r'[^\s,;()]+', h):
            t = t.strip('.:')
            if len(t) >= 2 and (not t.isascii() or re.search(r'[_^]', t)) or len(t) >= 8 and t.isalpha():
                toks.add(t)
    return {t for t in toks if t and t.lower() not in GENERIC and not re.fullmatch(r'[\d.]+', t)}


def candidates(name, per_unit=1000, max_units=4):
    rows = CORR.get(name, [])
    units, human = [], []
    for u, h, _ in rows:
        if u not in units:
            units.append(u)
        if h not in human:
            human.append(h)
    toks = tokens(human)
    out = []
    prio = sorted(units, key=lambda u: (0 if u in ('U0.3.1.4', 'U0.3.3.3.1') else 1, units.index(u)))
    used = 0
    for u in prio:
        anc = UNIT_ANCHOR.get(u)
        if not anc or anc not in SECTION or used >= max_units:
            continue
        words, got = 0, []
        for para in re.split(r'\n\s*\n', SECTION[anc]):
            if any(t in para for t in toks):
                para = ' '.join(para.split()[:600]) if len(para.split()) > 600 else para
                w = len(para.split())
                if words + w > per_unit:
                    break
                got.append((u, para))
                words += w
        if got:
            out += got
            used += 1
    return human, out


def keep(x):
    return CONE[x['name']][2] != 'true' and not x['proj']


def cat(x):
    if x['structure']:
        return 'prop-structure' if x['prop_valued'] else 'structure'
    if x['kind'] == 'ind':
        return 'inductive'
    return 'prop-def' if x['prop_valued'] else 'type-def' if x['type_valued'] else 'data-def'


def one(name):
    x = INFO[name]
    human, cands = candidates(name)
    rec = dict(name=name, cat=cat(x), signature=x['signature'], appendix_d=APPENDIX_D.get(name), human_names=human,
               inline=[], module=CONE[name][4])
    if cands:
        prompt = (EXTRACT + f'\n# LEAN NAME\n{name}\n\n# HUMAN NAMES (correspondence tables)\n' + '\n'.join(human) +
                  '\n\n# PARAGRAPHS\n\n' + '\n\n'.join(f'[unit {u}]\n{p}' for u, p in cands))
        out = codex(HERE / 'extract' / f'{name}.json', prompt, lambda o: isinstance(o.get('passages'), list),
                    effort='medium')
        for p in out['passages']:
            t = (p.get('text') or '').strip()
            if t and t in MAIN and t not in [q['text'] for q in rec['inline']]:
                rec['inline'].append(dict(unit=p.get('unit'), text=t))
            elif t:
                rec.setdefault('rejected_not_verbatim', []).append(t[:300])
    rec['status'] = ('appendix_d' if rec['appendix_d'] else 'inline' if rec['inline'] else
                     'unpublished_named' if human else 'internal')
    return rec


def main():
    names = [n for n, x in INFO.items() if keep(x)]
    with ThreadPoolExecutor(8) as ex:
        recs = list(ex.map(one, names))
    out = {r['name']: r for r in recs}
    (HERE / 'english.json').write_text(json.dumps(out, ensure_ascii=False, indent=1))
    from collections import Counter
    print(len(out), Counter(r['status'] for r in recs), Counter(r['cat'] for r in recs))


if __name__ == '__main__':
    main()
