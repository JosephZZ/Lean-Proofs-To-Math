#!/usr/bin/env python3
"""Interactive reader (replaces explainer.html + tree.html as the reader-facing page; the guide stays the home text).

One self-contained HTML file (no external network, no JS libraries): left pane = outline / graph of the unit tree
(resizable), right pane = the selected unit's explainer section + card essentials, or all units in tree order
("read in order", left selection follows the scroll). zh/en toggle. No model calls here: question titles come from
questions.py (questions/<U>.json); explainer text from explainer/units/<U>.json; cards are read from cards/ at build
time (a zh card field whose English text changed after translation, per changed_cards.json, falls back to English).
Pending units (no card yet) get placeholders and are picked up automatically on the next run.

Usage: build_reader.py [--longpaper-url URL] [--guide-url URL] [--out PATH]
"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[3] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import argparse, json, os, sqlite3, sys
sys.path.insert(0, f'{WORK}/reader/lib')
import rcommon as R
import rhtml as H
import titles_zh

HERE = os.path.dirname(os.path.abspath(__file__))
READER = R.READER
EXPL = f'{READER}/explainer/units'
KIND_ZH = {'Main Theorem': '主定理', 'Theorem': '定理', 'Proposition': '命题', 'Lemma': '引理', 'Corollary': '推论', 'Definition': '定义'}


def lab_zh(s):
    for a, b in KIND_ZH.items():
        if s.startswith(a + ' ') or s == a:
            return b + s[len(a):]
    return s


def kind_of(label):
    for a in KIND_ZH:
        if label == a or label.startswith(a + ' '):
            return a
    return label.split(' ')[0]


def agent_core(u):
    """The unit's literal core idea as the agents used it: the confirmed plan's core_idea of the passed run state
    (latest passed state with a paper), else the tree store record's core_idea."""
    best = None
    for r in ('TR1', 'TR2', 'TR3'):
        p = f'{R.REPO}/runs/{r}/units/{u}/state.json'
        if os.path.exists(p) and os.path.exists(f'{R.REPO}/runs/{r}/units/{u}/paper.md'):
            try:
                s = json.load(open(p))
            except Exception:
                continue
            if s.get('stage') == 'done' and s.get('outcome') == 'passed':
                m = os.path.getmtime(p)
                if not best or m > best[0]:
                    best = (m, s)
    if best:
        s = best[1]
        plan = ((s.get('closing') or {}).get('confirmed') or s.get('confirmed') or {}).get('plan') or {}
        if plan.get('core_idea'):
            return plan['core_idea']
    try:
        c = sqlite3.connect(f'file:{R.REPO}/runs/TR3/store.sqlite?mode=ro', uri=True)
        row = c.execute('select record from units where id=?', (u,)).fetchone()
        c.close()
        return json.loads(row[0]).get('core_idea') if row else None
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--longpaper-url', default='../../longpaper/long_paper.html')
    ap.add_argument('--guide-url', default='../guide/guide.html')
    ap.add_argument('--out', default=f'{HERE}/reader.html')
    a = ap.parse_args()
    D = R.load()
    info, tree, cards = D['info'], D['tree'], D['cards']
    TZ = titles_zh.load()
    changed = {}
    if os.path.exists(f'{READER}/changed_cards.json'):
        changed = json.load(open(f'{READER}/changed_cards.json')).get('cards', {})
    zhf = json.load(open(f'{HERE}/zh_fields.json')) if os.path.exists(f'{HERE}/zh_fields.json') else {}
    corezh = json.load(open(f'{HERE}/core_zh.json')) if os.path.exists(f'{HERE}/core_zh.json') else {}
    size = {}

    def sz(u):
        size[u] = 1 + sum(sz(c) for c in tree[u]['children'])
        return size[u]
    sz('U0')
    nodes, stats = {}, dict(nodes=0, ok=0, core=0, core_zh=0, pending=[], no_expl=[], no_zh=[], zh_stale={}, questions=0, no_question=[])
    for u in D['order']:
        i, c = info[u], cards.get(u)
        rec = json.load(open(f'{EXPL}/{u}.json')) if os.path.exists(f'{EXPL}/{u}.json') else {}
        qp = f'{HERE}/questions/{u}.json'
        qr = (json.load(open(qp)).get('final') if os.path.exists(qp) else None) if c else None
        lean = R.lean_decl(u, (c or {}).get('_meta', {}).get('run'))
        extra = []
        if u == 'U0':
            cx = sqlite3.connect(f'file:{R.LEAN_INDEX}?mode=ro', uri=True)
            row = cx.execute("select file,line from decl where name='New.grh'").fetchone()
            cx.close()
            if row:
                extra.append(dict(name='New.grh', file='src/' + row[0], line=row[1]))
        par = tree[u]['parent']
        pc = cards.get(par, {}) if par else {}
        role = next((r.get('role') for r in (pc.get('children_roles') or []) if r.get('unit') == u), None)
        pz = {}
        if par and os.path.exists(f'{EXPL}/{par}.json'):
            pz = json.load(open(f'{EXPL}/{par}.json')).get('zh_card') or {}
        role_zh = next((r.get('role') for r in (pz.get('children_roles') or []) if r.get('unit') == u), None)
        m_u, m_p = R.relabel_map(D['L'], u), (R.relabel_map(D['L'], par) if par else {})
        title = H.display_title(info, cards, u)
        core = agent_core(u) if c else None
        # zh card staleness: card changed since the zh translation was made
        stale = []
        card_zh = dict(rec.get('zh_card') or {})
        if c and card_zh:
            cur_sha = R.sha(json.dumps(c, sort_keys=True))
            if rec.get('card_sha') and rec['card_sha'] != cur_sha:
                for f in ('problem_solved', 'why_introduced'):
                    if not c.get(f):
                        continue
                    if c[f] and R.sha(c[f]) in zhf:          # re-translated by zh_fields.py
                        card_zh[f] = zhf[R.sha(c[f])]
                    elif f in (changed.get(u, {}).get('fields') or []):
                        stale.append(f)
        has_expl = bool(c and rec.get('en'))
        zh_ok = has_expl and rec.get('zh') and [p.get('kind') for p in rec['en']] == [p.get('kind') for p in rec['zh']]
        n = dict(id=u, label=i['label'], label_zh=lab_zh(i['label']), kind=kind_of(i['label']), kind_zh=KIND_ZH.get(kind_of(i['label']), kind_of(i['label'])),
                 num=i['section'], anchor=i['anchor'], depth=i['depth'], parent=par, children=tree[u]['children'], size=size[u],
                 status='ok' if c else 'pending', title=title, title_zh=TZ.get(title) or title,
                 lean=lean, lean_extra=extra,
                 role=R.relabel(role, m_p), role_zh=R.relabel(role_zh, m_p, zh=True),
                 card=R.relabel_card(R.clean_card(c), m_u) if c else None,
                 card_zh=R.relabel_card(card_zh, m_u, zh=True) if c and card_zh else None,
                 zh_stale=stale,
                 expl=[dict(kind=p['kind'], text=p['text']) for p in rec['en']] if has_expl else None,
                 expl_zh=[dict(kind=p['kind'], text=p['text']) for p in rec['zh']] if zh_ok else None,
                 core=core, core_zh=(corezh.get(R.sha(core)) or {}).get('zh') if core else None,
                 q=dict(en=qr['question'], zh=qr.get('question_zh'), type=qr.get('type')) if qr else None)
        nodes[u] = n
        stats['nodes'] += 1
        stats['ok'] += bool(c)
        stats['core'] += bool(n['core'])
        stats['core_zh'] += bool(n['core_zh'])
        if not c:
            stats['pending'].append(u)
        elif not has_expl:
            stats['no_expl'].append(u)
        if has_expl and not zh_ok:
            stats['no_zh'].append(u)
        if stale:
            stats['zh_stale'][u] = stale
        if qr:
            stats['questions'] += 1
        elif c:
            stats['no_question'].append(u)
    # tree (DFS) order = section order
    order = []

    def dfs(u):
        order.append(u)
        for ch in tree[u]['children']:
            dfs(ch)
    dfs('U0')
    data = dict(nodes=nodes, order=order, root='U0', lp=a.longpaper_url)
    css = open(f'{HERE}/reader.css').read()
    js = open(f'{HERE}/reader.js').read()
    bar = (f'<header class="top"><span class="t"><span class="en">RH proof · Reader</span><span class="zh">RH 证明 · 阅读器</span></span>'
           f'<a href="{a.guide_url}"><span class="en">Guide</span><span class="zh">导读</span></a>'
           f'<a href="{a.longpaper_url}"><span class="en">Long paper</span><span class="zh">长论文</span></a>'
           '<span class="sp"></span>'
           '<span class="seg"><button class="tg" data-mode="single" data-t="single"></button><button class="tg" data-mode="read" data-t="read"></button></span>'
           '<button class="tg lang" data-l="en">EN</button><button class="tg lang" data-l="zh">中文</button>'
           '<button class="tg" onclick="setTheme(document.documentElement.getAttribute(\'data-theme\')===\'dark\'?\'light\':\'dark\')" title="theme">◐</button></header>')
    left = ('<div id="left"><div class="ltools"><span class="seg"><button class="tg" data-view="outline" data-t="outline"></button>'
            '<button class="tg" data-view="graph" data-t="graph"></button></span><span class="sp"></span>'
            '<span id="otools"><button class="tg" id="oexp" data-t="expand"></button> <button class="tg" id="ocol" data-t="collapse"></button></span>'
            '<span id="gtools"><button class="tg" id="gexp" data-t="expand"></button> <button class="tg" id="gcol" data-t="collapse"></button> '
            '<button class="tg" id="gfit" data-t="fit"></button></span></div>'
            '<div id="outline"></div><div id="graph"><svg id="gsvg"></svg><div class="g-legend"></div></div></div>')
    body = (bar + '<div id="app">' + left + '<div id="split" title="drag to resize; double-click to reset"></div><main id="right"></main></div>'
            '<script>const DATA=' + json.dumps(data, ensure_ascii=False).replace('</', '<\\/') + ';</script>')
    html = H.page('RH Proof Reader', body, extra_head=f'<style>{css}</style>', extra_js=f'<script>{js}</script>')
    # H.CSS defines `main{max-width:860px;padding}` for the article pages; neutralise for the app pane
    html = html.replace('</head>', '<style>main#right{max-width:none;padding:0}</style></head>', 1)
    open(a.out, 'w', encoding='utf-8').write(html)
    json.dump(stats, open(f'{HERE}/reader_stats.json', 'w'), indent=1)
    print({k: (v if not isinstance(v, (list, dict)) else len(v)) for k, v in stats.items()}, '->', a.out)


if __name__ == '__main__':
    main()
