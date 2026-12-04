"""Journal version -> linked HTML fragment (no model calls).

    build_web.py [--part 2]   ->  out/<part>/web.json  {body: html, units: {...}, journal_map: {unit_id: '#j-<num>'}, check: {...}}

Every journal block (one per unit) gets an id j-<num> and an expandable link panel:
  Detailed Proof section (long_paper.html#u-...), Lean declaration in the product repo (GitHub file#line),
  Explanation Graph node (reader.html?unit=...), parent / child blocks in the journal, and every
  Detailed Proof pointer of the block (each with its Lean declaration when the entry has one).
Inline "(Detailed Proof, Lemma 2.1.1.A5)" pointers (older texts: "(Full Proof, ...)") become links, labelled Detailed Proof; "Theorem 2.1.1" mentions of journal blocks link inside the page.
The site build (site-v1/build_site.py) wraps the fragment into journal.html and adds the back-links.
"""
import argparse
import csv
import html
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RW = HERE.parent
GH = 'https://github.com/JosephZZ/Understanding-the-Riemann-Hypothesis-Proof/blob/main/'
LP_URL, RD_URL = 'long_paper.html', 'reader.html'
NUM = r'\d+(?:\.\d+)*(?:\.A\d+)?[a-z]?'


def load_maps():
    lp = (RW / 'longpaper' / 'long_paper.md').read_text()
    num2anchor, anchor2label = {}, {}
    for m in re.finditer(r'<a id="(a-[^"]+)"></a>\s*\n\s*\*\*((?:Lemma|Proposition|Theorem|Corollary|Claim)[^*]*?)\*\*', lp):
        lab = m.group(2).strip().rstrip('.')
        n = re.search(NUM + r'$', lab.split(' (')[0].strip())
        if n:
            num2anchor.setdefault(n.group(0), m.group(1))
            anchor2label[m.group(1)] = lab
    for m in re.finditer(r'<a id="(l-[^"]+)"></a>\s*\n?\s*\*{1,2}((?:Claim|Lemma|Proposition|Corollary) [^*]*?)\*{1,2}', lp):
        n = re.search(NUM, m.group(2))
        anchor2label.setdefault(m.group(1), m.group(2).strip().rstrip('.'))
        if n:
            num2anchor.setdefault(n.group(0), m.group(1))
    for m in re.finditer(r'\[(?:Claim|Lemma|Proposition|Theorem|Corollary)s? (' + NUM + r')\]\(#((?:l|a|u)-[^)\s]+)\)', lp):
        num2anchor.setdefault(m.group(1), m.group(2))
    L = json.loads((RW / 'longpaper' / 'labels.json').read_text())['units']
    units = {v['display_number']: dict(uid=u, anchor=v['anchor'], label=v['label'], title=v.get('title', ''))
             for u, v in L.items() if not v.get('known')}
    for n, v in units.items():
        num2anchor[n] = v['anchor']
    idx = {r['declaration']: (r['file'], r['line']) for r in csv.DictReader(open(RW / 'product' / 'index.tsv'), delimiter='\t')}
    rd = (RW / 'site-v1' / 'reader.html').read_text()
    data = json.loads(re.search(r'const DATA=(\{.*?\});</script>', rd, re.S).group(1))
    unit_lean = {u: (n.get('lean') or {}).get('name') for u, n in data['nodes'].items()}
    return num2anchor, anchor2label, units, idx, unit_lean


def lean_of_anchor(a, idx):
    name = a[2:].replace('-', '.')
    return (name,) + idx[name] if name in idx else None


def lean_link(name, idx):
    if name and name in idx:
        f, line = idx[name]
        return f'<a class="jl-lean" href="{GH}{html.escape(f)}#L{line}" target="_blank" rel="noopener"><code>{html.escape(name)}</code> ↗</a>'
    return f'<code>{html.escape(name)}</code>' if name else ''


def render(md):
    from markdown_it import MarkdownIt
    mdit = MarkdownIt('commonmark', {'html': True, 'breaks': False}).enable('table')
    store = []

    def protect(m):
        store.append(m.group(0))
        return f'MXPH{len(store) - 1}Q'
    t = re.sub(r'\$\$.*?\$\$|\$[^$\n]+\$', protect, md, flags=re.S)
    # plain-text sub/superscripts written as _{...} / ^{...} (innermost first); single-character ones are left alone
    for _ in range(4):
        t2 = re.sub(r'(?<!\\)_\{([^{}\n]*)\}', r'<sub>\1</sub>', t)
        t2 = re.sub(r'(?<!\\)\^\{([^{}\n]*)\}', r'<sup>\1</sup>', t2)
        if t2 == t:
            break
        t = t2
    # no markdown links are written by the model; brackets are mathematics ([x](h) must not become a link)
    t = re.sub(r'(`+[^`]*?`+|<[a-zA-Z/][^>\n]*>)|([_\[\]])', lambda m: m.group(1) or '\\' + m.group(2), t)
    h = mdit.render(t)
    return re.sub(r'MXPH(\d+)Q', lambda m: html.escape(store[int(m.group(1))]), h)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--part', default='2')
    ap.add_argument('--paper', action='store_true', help='the full journal paper (out/paper)')
    a = ap.parse_args()
    if a.paper:
        sys.path.insert(0, str(HERE))
        return build_paper()
    OUT = HERE / 'out' / a.part
    final = json.loads((OUT / 'final.json').read_text())
    num2anchor, anchor2label, units, idx, unit_lean = load_maps()
    order = list(final)
    check = {'pointers': 0, 'pointer_labels': 0, 'unresolved': [], 'inline_journal_links': 0, 'blocks': len(order),
             'blocks_without_lean': [], 'pointer_lean': 0}
    blocks, jmap = [], {}
    for num in order:
        u = units[num]
        jmap[u['uid']] = f'#j-{num}'
        text = final[num]['text']
        ptrs = []

        def ptr(m):
            inner = m.group(1)
            check['pointers'] += 1

            def lab(mm):
                n = mm.group(0)
                if n not in num2anchor:
                    check['unresolved'].append((num, n))
                    return n
                check['pointer_labels'] += 1
                anc = num2anchor[n]
                ptrs.append(anc)
                return f'<a class="jl-fp" href="{LP_URL}#{anc}" target="_blank" rel="noopener">{n}</a>'
            body = re.sub(r'(?<![\w.])' + NUM + r'(?![\w])', lab, inner)
            return f'<span class="jl-ptr">(Detailed Proof, {body})</span>'
        text = re.sub(r'\((?:Full|Detailed) Proof,\s*([^()]*(?:\([^()]*\)[^()]*)*)\)', ptr, text)

        def jlink(m):
            n = m.group(2)
            if n in final and n != num:
                check['inline_journal_links'] += 1
                return f'<a class="jl-j" href="#j-{n}">{m.group(1)} {n}</a>'
            return m.group(0)
        # journal-internal mentions outside existing links
        parts = re.split(r'(<a [^>]*>.*?</a>)', text)
        text = ''.join(p if p.startswith('<a ') else re.sub(r'\b(Theorem|Proposition|Lemma)\s+(' + NUM + r')\b(?!\.A)', jlink, p)
                       for p in parts)
        parent = num.rsplit('.', 1)[0] if '.' in num else ''
        kids = [n for n in order if '.' in n and n.rsplit('.', 1)[0] == num]
        ln = unit_lean.get(u['uid'])
        if not (ln and ln in idx):
            check['blocks_without_lean'].append(num)
        rows = [f'<div><b>Detailed Proof</b> <a href="{LP_URL}#{u["anchor"]}" target="_blank" rel="noopener">§{num} {html.escape(u["title"] or "")} ↗</a></div>',
                f'<div><b>Lean</b> {lean_link(ln, idx) or "—"}</div>',
                f'<div><b>Explanation Graph</b> <a href="{RD_URL}?unit={u["uid"]}" target="_blank" rel="noopener">{u["uid"]} ↗</a></div>']
        if parent and parent in final:
            rows.append(f'<div><b>Used by</b> <a href="#j-{parent}">{html.escape(units[parent]["label"])}</a></div>')
        if kids:
            rows.append('<div><b>Uses</b> ' + ', '.join(f'<a href="#j-{k}">{html.escape(units[k]["label"])}</a>' for k in kids) + '</div>')
        seen = []
        for anc in ptrs:
            if anc in seen or anc.startswith('u-'):
                continue
            seen.append(anc)
        if seen:
            items = []
            for anc in seen:
                lv = lean_of_anchor(anc, idx) if anc.startswith('a-') else None
                if lv:
                    check['pointer_lean'] += 1
                items.append(f'<li><a href="{LP_URL}#{anc}" target="_blank" rel="noopener">{html.escape(anchor2label.get(anc, anc))} ↗</a>'
                             + (f' · {lean_link(lv[0], idx)}' if lv else '') + '</li>')
            rows.append('<div><b>Omitted steps (complete proofs)</b><ul>' + ''.join(items) + '</ul></div>')
        tier = final[num]['tier'].lower()
        bar = (f'<details class="jl"><summary><span class="jl-n">{html.escape(u["label"])}</span>'
               f'<span class="jl-tier jl-{tier}">{tier}</span><span class="jl-hint">links ⇄</span></summary>'
               f'<div class="jl-body">{"".join(rows)}</div></details>')
        blocks.append(f'<section class="jb" id="j-{num}" data-unit="{u["uid"]}">{bar}{render(text)}</section>')
    web = {'part': a.part, 'body': '\n'.join(blocks), 'journal_map': jmap, 'check': check}
    (OUT / 'web.json').write_text(json.dumps(web, ensure_ascii=False))
    print(json.dumps(check, ensure_ascii=False)[:1500])



# ---------------- full journal paper (paper.py + frame.py) ----------------
def build_paper():
    import paper as PA
    OUT = HERE / 'out' / 'paper'
    F = json.loads((OUT / 'final.json').read_text())
    blocks = json.loads((OUT / 'structure.json').read_text())
    num2anchor, anchor2label, units, idx, unit_lean = load_maps()
    PL = PA.PL
    lab2unit = {PL[n]['label']: n for n in PL}
    check = {'pointers': 0, 'pointer_labels': 0, 'unresolved': [], 'inline_journal_links': 0, 'blocks': 0,
             'blocks_without_lean': [], 'pointer_lean': 0}
    LABRE = re.compile(r'\b((?:Main )?Theorem|Proposition|Lemma|Claim|Corollary)s?\s+(\d+\.\d+[a-z]?)\b')

    def link_text(text, num, ptrs):
        def ptr(m):
            check['pointers'] += 1

            def lab(mm):
                n = mm.group(0)
                if n not in num2anchor:
                    check['unresolved'].append((num, n))
                    return n
                check['pointer_labels'] += 1
                ptrs.append(num2anchor[n])
                return f'<a class="jl-fp" href="{LP_URL}#{num2anchor[n]}" target="_blank" rel="noopener">{n}</a>'
            return '<span class="jl-ptr">(Detailed Proof, ' + re.sub(r'(?<![\w.§])(?<!Step )(?<!Steps )(?<!part )' + NUM + r'(?![\w])', lab, m.group(1)) + ')</span>'
        text = re.sub(r'\((?:Full|Detailed) Proof,\s*([^()]*(?:\([^()]*\)[^()]*)*)\)', ptr, text)

        def jlink(m):
            key = f'{m.group(1)} {m.group(2)}'.replace('Main ', '')
            u = lab2unit.get(key) or lab2unit.get(f'{m.group(1).rstrip("s")} {m.group(2)}')
            if u and u != num:
                check['inline_journal_links'] += 1
                return f'<a class="jl-j" href="#j-{u}">{m.group(0)}</a>'
            return m.group(0)
        parts = re.split(r'(<a [^>]*>.*?</a>|<span class="jl-ptr">.*?</span>)', text)
        text = ''.join(p if p.startswith('<a ') or p.startswith('<span') else LABRE.sub(jlink, p) for p in parts)
        text = re.sub(r'\bAppendix ([A-D])\b(?![^<]*</a>)', r'<a class="jl-j" href="#app\1">Appendix \1</a>', text)
        return text

    def panel(num, ptrs, appx=False):
        u = units[num]
        p = PL[num]
        ln = unit_lean.get(u['uid'])
        if not (ln and ln in idx):
            check['blocks_without_lean'].append(num)
        parent = u.get('parent') or (num.rsplit('.', 1)[0] if '.' in num else '')
        kids = [k for k in PL if '.' in k and k.rsplit('.', 1)[0] == num]
        rows = [f'<div><b>Detailed Proof</b> <a href="{LP_URL}#{u["anchor"]}" target="_blank" rel="noopener">§{num} {html.escape(u["title"] or "")} ↗</a></div>',
                f'<div><b>Lean</b> {lean_link(ln, idx) or "—"}</div>',
                f'<div><b>Explanation Graph</b> <a href="{RD_URL}?unit={u["uid"]}" target="_blank" rel="noopener">{u["uid"]} ↗</a></div>']
        if parent in PL:
            rows.append(f'<div><b>Used by</b> <a href="#j-{parent}">{html.escape(PL[parent]["label"])}</a></div>')
        if kids:
            rows.append('<div><b>Uses</b> ' + ', '.join(f'<a href="#j-{k}">{html.escape(PL[k]["label"])}</a>' for k in kids) + '</div>')
        if p['role'] == 'appendix':
            rows.append(f'<div><b>Proof</b> <a href="#ja-{num}">Appendix {p["appx"]}</a></div>' if not appx else
                        f'<div><b>Statement</b> <a href="#j-{num}">{html.escape(p["label"])}</a></div>')
        seen = [a for i, a in enumerate(ptrs) if a not in ptrs[:i] and not a.startswith('u-')]
        if seen:
            items = []
            for anc in seen:
                lv = lean_of_anchor(anc, idx) if anc.startswith('a-') else None
                if lv:
                    check['pointer_lean'] += 1
                items.append(f'<li><a href="{LP_URL}#{anc}" target="_blank" rel="noopener">{html.escape(anchor2label.get(anc, anc))} ↗</a>'
                             + (f' · {lean_link(lv[0], idx)}' if lv else '') + '</li>')
            rows.append('<div><b>Omitted steps (complete proofs)</b><ul>' + ''.join(items) + '</ul></div>')
        tier = F[num]['tier'].lower()
        title = ('Proof of ' if appx else '') + p['label']
        return (f'<details class="jl"><summary><span class="jl-n">{html.escape(title)}</span>'
                f'<span class="jl-tier jl-{tier}">{tier}</span><span class="jl-hint">links ⇄</span></summary>'
                f'<div class="jl-body">{"".join(rows)}</div></details>')

    out, toc, jmap = [], [], {}
    for b in blocks:
        k = b['kind']
        if k == 'title':
            out.append(f'<h1 class="jp-title">{html.escape(b["text"])}</h1>')
        elif k == 'abstract':
            out.append('<div class="jp-abstract">' + render('**Abstract.** ' + link_text(b['text'], '', [])) + '</div>')
        elif k in ('h2', 'h3'):
            out.append(f'<{k} id="{b["id"]}">{html.escape(b["text"])}</{k}>')
            toc.append((k, b['id'], b['text']))
        elif k == 'prose':
            out.append('<div class="jp-prose">' + render(link_text(b['text'], '', [])) + '</div>')
        elif k == 'unit':
            num = b['unit']
            ptrs = []
            body = render(link_text(F[num]['text'], num, ptrs))
            jmap[units[num]['uid']] = f'#j-{num}'
            check['blocks'] += 1
            out.append(f'<section class="jb" id="j-{num}" data-unit="{units[num]["uid"]}">{panel(num, ptrs)}{body}</section>')
        elif k == 'appx':
            num = b['unit']
            ptrs = []
            body = render(link_text(f"**Proof of {PL[num]['label']}.** " + F[num]['appendix_text'], num, ptrs))
            out.append(f'<section class="jb" id="ja-{num}" data-unit="{units[num]["uid"]}">{panel(num, ptrs, appx=True)}{body}</section>')
    tochtml = '<nav class="jp-toc"><b>Contents</b><ul>' + ''.join(
        f'<li class="{k}"><a href="#{i}">{html.escape(t)}</a></li>' for k, i, t in toc) + '</ul></nav>'
    body = out[0] + ''.join(out[1:2]) + tochtml + ''.join(out[2:])
    web = {'part': 'paper', 'body': body, 'journal_map': jmap, 'check': check}
    (OUT / 'web.json').write_text(json.dumps(web, ensure_ascii=False))
    print(json.dumps({k: (v if not isinstance(v, list) else len(v)) for k, v in check.items()}))
    print('unresolved sample', check['unresolved'][:10])


if __name__ == '__main__':
    main()
