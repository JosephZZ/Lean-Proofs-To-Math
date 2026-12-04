#!/usr/bin/env python3
"""Minimal Markdown -> LaTeX converter for paper.md (Unicode-linear math)."""
import re, sys, collections
src, dst, mode = sys.argv[1], sys.argv[2], sys.argv[3]  # mode: amsart | a4-12
stats = collections.Counter()
SPECIAL = {'#':r'\#','$':r'\$','%':r'\%','&':r'\&','~':r'\textasciitilde{}',
           '\\':r'\textbackslash{}','{':r'\{','}':r'\}','<':r'\textless{}','>':r'\textgreater{}',
           '|':r'\textbar{}', '\u3000':r'\quad{}'}

def balanced(s, i, o, c):
    """s[i]==o; return index of matching c or -1."""
    d = 0
    for j in range(i, len(s)):
        if s[j] == o: d += 1
        elif s[j] == c:
            d -= 1
            if d == 0: return j
    return -1

def esc(s):
    out = []; i = 0
    while i < len(s):
        ch = s[i]
        if ch in '^_' and i + 1 < len(s):
            cmd = r'\textsuperscript' if ch == '^' else r'\textsubscript'
            nx = s[i+1]
            if nx in '{(':
                j = balanced(s, i+1, nx, '}' if nx == '{' else ')')
                if j > 0:
                    out.append(cmd + '{' + esc(s[i+2:j]) + '}'); stats['script'] += 1; i = j + 1; continue
            m = re.match(r'−?[^\W_][^\W_′]*|[^\s\w,.;:()\[\]{}=<>|]', s[i+1:])
            if m:
                out.append(cmd + '{' + esc(m.group(0)) + '}'); stats['script'] += 1; i += 1 + m.end(); continue
            out.append(r'\textasciicircum{}' if ch == '^' else r'\_'); stats['literal_' + ch] += 1; i += 1; continue
        if s.startswith('overline{', i):
            j = balanced(s, i + 8, '{', '}')
            if j > 0:
                out.append(r'\ovl{' + esc(s[i+9:j]) + '}'); stats['overline'] += 1; i = j + 1; continue
        if ch == '^': out.append(r'\textasciicircum{}'); i += 1; continue
        if ch == '_': out.append(r'\_'); i += 1; continue
        out.append(SPECIAL.get(ch, ch)); i += 1
    return ''.join(out)

def inline(s):
    # code spans none in source; handle **bold** then *italic*
    parts = re.split(r'(\*\*[^*]+?\*\*|(?<![\w*])\*(?=\S)[^*]+?(?<=\S)\*(?![\w*]))', s)
    out = []
    for p in parts:
        if p.startswith('**') and p.endswith('**') and len(p) > 4:
            out.append(r'\textbf{' + inline(p[2:-2]) + '}')
        elif len(p) > 2 and p.startswith('*') and p.endswith('*') and not p.startswith('**'):
            out.append(r'\emph{' + inline(p[1:-1]) + '}')
        else:
            out.append(esc(p))
    return ''.join(out)

lines = open(src, encoding='utf-8').read().split('\n')
body = []; title = None; abstract = None; prev_heading = None
i = 0; n = len(lines)
def is_list(l): return re.match(r'^\s*(?:[-*+]|\d+[.)])\s+', l)
while i < n:
    l = lines[i]
    if not l.strip(): i += 1; continue
    m = re.match(r'^(#{1,6})\s+(.*)$', l)
    if m:
        lvl, txt = len(m.group(1)), m.group(2).strip()
        i += 1
        if lvl == 1 and title is None: title = txt; continue
        if (lvl, txt) == prev_heading: stats['dup_heading_dropped'] += 1; continue
        prev_heading = (lvl, txt)
        cmd = {2: 'section', 3: 'subsection'}.get(lvl, 'subsubsection')
        body.append('\\%s*{%s}' % (cmd, inline(txt))); stats['heading'] += 1
        if txt.startswith('Appendix A'): body.append(r'\label{appstart}')
        continue
    prev_heading = None
    if l.startswith('|') and i + 1 < n and re.fullmatch(r'\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?', lines[i+1].strip()):
        rows = []
        while i < n and lines[i].startswith('|'):
            rows.append(lines[i]); i += 1
        cells = [[c.strip() for c in r.strip().strip('|').split('|')] for r in rows]
        cells = [r for r in cells if not all(re.fullmatch(r':?-+:?', c) for c in r)]
        k = max(len(r) for r in cells)
        w = [0.28] + [0.68/(k-1)]*(k-1) if k > 1 else [0.95]
        spec = ''.join(r'p{%.3f\linewidth}' % x for x in w)
        t = [r'\begin{longtable}{%s}\toprule' % spec]
        for ri, r in enumerate(cells):
            r = r + ['']*(k-len(r))
            t.append(' & '.join(inline(c) for c in r) + r' \\' + (r'\midrule' if ri == 0 else ''))
        t.append(r'\bottomrule\end{longtable}')
        body.append('\n'.join(t)); stats['table'] += 1; continue
    if l.startswith('>'):
        q = []
        while i < n and lines[i].startswith('>'):
            q.append(lines[i][1:].strip()); i += 1
        body.append(r'\begin{quote}' + r'\\'.join(inline(x) for x in q if x) + r'\end{quote}')
        stats['display'] += 1; continue
    if is_list(l):
        items = []
        while i < n and lines[i].strip():
            mm = is_list(lines[i])
            if mm:
                lab = lines[i][:mm.end()].strip()
                items.append([lab, lines[i][mm.end():].strip()])
            else:
                items[-1][1] += ' ' + lines[i].strip()
            i += 1
        # absorb following blank-separated items of same list
        while i < n and not lines[i].strip() and i + 1 < n and is_list(lines[i+1]):
            i += 1
            while i < n and lines[i].strip():
                mm = is_list(lines[i])
                if mm: items.append([lines[i][:mm.end()].strip(), lines[i][mm.end():].strip()])
                else: items[-1][1] += ' ' + lines[i].strip()
                i += 1
        t = [r'\begin{itemize}']
        for lab, txt in items:
            lab = r'\textbullet' if lab in '-*+' else esc(lab)
            t.append(r'\item[%s] %s' % (lab, inline(txt)))
        t.append(r'\end{itemize}')
        body.append('\n'.join(t)); stats['list'] += 1; continue
    para = []
    while i < n and lines[i].strip() and not re.match(r'^#{1,6}\s', lines[i]) \
            and not lines[i].startswith('>') and not (para and is_list(lines[i])):
        para.append(lines[i].strip()); i += 1
    txt = ' '.join(para)
    if abstract is None and txt.startswith('**Abstract.**'):
        abstract = inline(txt[len('**Abstract.**'):].strip()); continue
    body.append(inline(txt)); stats['para'] += 1

if mode == 'amsart':
    pre = r'''\documentclass[11pt,letterpaper]{amsart}
'''
else:
    pre = r'''\documentclass[12pt,a4paper]{article}
\usepackage[margin=1in]{geometry}
'''
pre += r'''\usepackage{fontspec}
\directlua{
luaotfload.add_fallback("mathfb", {
  "STIXTwoText:mode=node;", "STIXTwoMath:mode=node;", "DejaVuSerif:mode=node;",
  "FreeSerif:mode=node;", "DejaVuSans:mode=node;"})
}
\setmainfont{Latin Modern Roman}[RawFeature={fallback=mathfb}]
\usepackage{longtable,booktabs,array}
\usepackage{fixltx2e}
\newcommand{\ovl}[1]{$\overline{\mbox{#1}}$}
\setlength{\emergencystretch}{3em}
\tolerance=2000
\usepackage[hidelinks]{hyperref}
'''.replace(r'\usepackage{fixltx2e}' + '\n', '')
doc = pre + (r'\title[Theta-lift covolumes]{' if mode == 'amsart' else r'\title{') + inline(title or '') + '}\n'
if mode == 'amsart':
    doc += r'\begin{document}' + '\n' + r'\begin{abstract}' + (abstract or '') + r'\end{abstract}' + '\n\\maketitle\n'
else:
    doc += r'\date{}\begin{document}\maketitle' + '\n' + r'\begin{abstract}' + (abstract or '') + r'\end{abstract}' + '\n'
doc += '\n\n'.join(body) + '\n\\end{document}\n'
open(dst, 'w', encoding='utf-8').write(doc)
print(dict(stats), file=sys.stderr)
