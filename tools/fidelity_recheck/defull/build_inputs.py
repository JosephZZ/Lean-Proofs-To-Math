"""Scope and writer inputs for the Appendix D completion.

Scope S = definitions of the statement cone (defcheck/cone.tsv) minus instances, structure projections and auxiliary
names, that the paper names: an Appendix D entry, or an exact match in the correspondence tables (human <-> Lean pairs
of runs/TR*/units/*/state.json), or a unique dot-notation match. The other definitions are internal: no entry; their
Lean source is expanded inside the entries that use them.
Output: entries_in.json {name: {...}}, layers.json
"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[3] / 'py'))
from rhpaths import REPO, WORK  # machine paths: py/rhpaths.py
import collections
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import recheck as R  # noqa: E402

RW = WORK
SUF = os.environ.get('BI_SUFFIX', '')
INFO = {x['name']: x for x in json.loads((HERE / f'info{SUF}.json').read_text())}
CONE = {l.split('\t')[0]: l.split('\t') for l in (HERE / f'cone{SUF}.tsv').read_text().splitlines()}
KEEP = set(json.loads((HERE / f'keep{SUF}.json').read_text()))
LP = (RW / 'longpaper' / 'long_paper.md').read_text()
LABELS = json.loads((RW / 'longpaper' / 'labels.json').read_text())
MAIN = LP[:LP.index('## Appendix A.')]
APPD = LP[LP.index('## Appendix D.'):LP.index('## List of theorems')]

APPENDIX_D = {}
for m in re.finditer(r'<a id="(d-[^"]+)"></a>\*\*Definition ([^*]+?)\*\* \(([^)]*(?:\([^)]*\)[^)]*)*)\)\. (.*?) \*Lean: `([^`]+)`\.\*', APPD):
    APPENDIX_D.setdefault(m.group(5), dict(label=m.group(2), human=m.group(3), text=m.group(4).strip()))

# unit order in the paper
_anchors = [(m.start(), m.group(1)) for m in re.finditer(r'<a id="(u-[^"]+)"></a>', MAIN)]
SECTION = {}
for i, (pos, anc) in enumerate(_anchors):
    SECTION[anc] = MAIN[pos:(_anchors[i + 1][0] if i + 1 < len(_anchors) else len(MAIN))]
ANCHOR_POS = {a: i for i, (_, a) in enumerate(_anchors)}
UNITS = LABELS['units']
UPOS = {u: ANCHOR_POS.get(v['anchor'], 10 ** 6) for u, v in UNITS.items() if not v.get('known')}
DEF_FIRST = {n: d['first_unit'] for n, d in LABELS['definitions'].items()}


def correspondence():
    last = collections.defaultdict(set)
    for n in KEEP:
        last[n.split('.')[-1]].add(n)
    corr = collections.defaultdict(lambda: collections.defaultdict(set))   # name -> unit -> humans
    for f in Path(f'{REPO}/runs').glob('TR*/units/*/state.json'):
        uid = f.parent.name
        s = json.loads(f.read_text())

        def walk(o):
            if isinstance(o, dict):
                if isinstance(o.get('human'), str) and isinstance(o.get('lean'), str):
                    for t in set(re.findall(r"[^\s(),:\[\]{}⟨⟩·∘→↦=<>≤≥+*/\-]+", o['lean'])):
                        t = t.strip('.@')
                        hit = None
                        if t in KEEP:
                            hit = t
                        elif '.' in t:
                            lc = t.split('.')[-1]
                            cs = last.get(lc, ())
                            if len(cs) == 1 and len(lc) >= 3:
                                hit = next(iter(cs))
                        if hit:
                            corr[hit][uid].add(o['human'])
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(s)
    return corr


def collapsed_dag():
    E = collections.defaultdict(set)
    for l in (HERE / f'edges{SUF}.tsv').read_text().splitlines():
        a, b = l.split('\t')
        if a in INFO and b in INFO:
            E[a].add(b)

    def deps(n):
        out, st, vis = set(), list(E[n]), set()
        while st:
            x = st.pop()
            if x in vis:
                continue
            vis.add(x)
            if x in KEEP and x != n:
                out.add(x)
            elif x != n:
                st += E[x]
        return out
    return {n: sorted(deps(n)) for n in KEEP}


def cat(x):
    if x['structure']:
        return 'prop-structure' if x['prop_valued'] else 'structure'
    if x['kind'] == 'ind':
        return 'prop-inductive' if x['prop_valued'] else 'inductive'
    return 'prop-def' if x['prop_valued'] else 'type-def' if x['type_valued'] else 'data-def'


def tokens(human):
    toks = set()
    for h in human:
        for t in re.split(r'[,;]\s*|\s+and\s+', h):
            t = t.strip(' .()')
            if 3 <= len(t) <= 40 and (' ' in t or not t.isascii() or re.search(r'[_^(]', t)):
                toks.add(t)
    return toks


def references(units_humans, limit=450):
    """A few paragraphs of the first sections naming the object (reference only; may be unrelated)."""
    out, words = [], 0
    for u in sorted(units_humans, key=lambda u: UPOS.get(u, 10 ** 6))[:3]:
        anc = UNITS.get(u, {}).get('anchor')
        if anc not in SECTION:
            continue
        toks = tokens(units_humans[u])
        for para in re.split(r'\n\s*\n', SECTION[anc]):
            if toks and any(t in para for t in toks) and len(para.split()) < 250:
                w = len(para.split())
                if words + w > limit:
                    return out
                out.append(dict(unit=u, text=para.strip()))
                words += w
                break
    return out


def main():
    corr = correspondence()
    dag = collapsed_dag()
    scope = {n for n in KEEP if n in APPENDIX_D or corr.get(n)}
    internal = KEEP - scope
    entries = {}
    for n in sorted(scope):
        uh = {u: sorted(h) for u, h in corr.get(n, {}).items()}
        humans = sorted({h for hs in uh.values() for h in hs})
        final_units = [u for u in uh if u in UPOS]
        first = DEF_FIRST.get(n) or (min(final_units, key=lambda u: UPOS[u]) if final_units else None)
        # lower entries and internal helpers to expand
        lower, expand, st, seen = [], [], list(dag[n]), set()
        while st:
            x = st.pop(0)
            if x in seen:
                continue
            seen.add(x)
            if x in scope:
                lower.append(x)
            else:
                expand.append(x)
                st += dag[x]
        entries[n] = dict(name=n, cat=cat(INFO[n]), signature=INFO[n]['signature'], module=CONE[n][4],
                          fields=INFO[n]['fields'], appendix_d=APPENDIX_D.get(n), human_names=humans[:12],
                          first_unit=first, lower=sorted(lower), direct_lower=sorted(d for d in dag[n] if d in scope),
                          expand=expand, references=references(uh))
    # layers over scope (internal nodes collapsed)
    depS = {n: set(entries[n]['lower']) for n in entries}
    layer, remaining = {}, set(entries)
    k = 0
    while remaining:
        ready = {n for n in remaining if not ((depS[n] & remaining) - {n})}
        if not ready:   # cycle: take the minimal-degree nodes
            m = min(len((depS[n] & remaining) - {n}) for n in remaining)
            ready = {n for n in remaining if len((depS[n] & remaining) - {n}) == m}
        for n in ready:
            layer[n] = k
        remaining -= ready
        k += 1
    for n in entries:
        entries[n]['layer'] = layer[n]
    (HERE / f'entries_in{SUF}.json').write_text(json.dumps(entries, ensure_ascii=False, indent=1))
    (HERE / f'dag_full{SUF}.json').write_text(json.dumps(dag))
    c = collections.Counter(layer.values())
    print('scope', len(scope), 'internal', len(internal), 'appendix_d', sum(1 for n in scope if n in APPENDIX_D),
          'no first unit', sum(1 for e in entries.values() if not e['first_unit']), 'layers', k, sorted(c.items())[:12],
          collections.Counter(e['cat'] for e in entries.values()))


if __name__ == '__main__':
    main()
