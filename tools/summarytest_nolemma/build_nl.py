"""No-lemma condition: copy of s5/build_s3.py; the ONLY change to the receiver material is that the whole library section
(known results + appendix lemmas) is removed. The library is shown to the judges only, as a "NOT shown" section. All 113 live units."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import REPO, WORK  # machine paths: py/rhpaths.py
"""Stage-3 receiver check (METHOD.md 3.2.3, simplified): build prompts for every live unit not yet covered
(all leaves, uncovered non-leaves, units whose summaries changed in split_apply/CHANGES.md).
Material exactly as build_full.py: full library/definition text, empty entries filled from runs/<RUN>/store.sqlite.
Read-only on runs."""
import json, os, glob, sqlite3
R = f'{REPO}/runs'
ST = f'{WORK}/summarytest'
OUT = os.environ.get('NL_OUT', f'{WORK}/summarytest_nolemma')
# split_apply4 overlay: new core ideas and lemma->proposition promotions (read by every downstream builder)
OVERLAY = f'{WORK}/split_apply4/overlay.json'
OV = json.load(open(OVERLAY)) if os.path.exists(OVERLAY) else {'core_idea': {}, 'promote': {}, 'prop_names': {}}
_c = sqlite3.connect(f'file:{R}/TR3/store.sqlite?mode=ro', uri=True)
LIVE = [r[0] for r in _c.execute("SELECT id FROM units WHERE status IN ('passed','skeleton') ORDER BY id")]
# run that holds the unit's passed state
g = {}
for u in LIVE:
    for run in ('TR2', 'TR3'):
        p = f'{R}/{run}/units/{u}/state.json'
        if os.path.exists(p) and json.load(open(p)).get('outcome') == 'passed': g[u] = run
SKELETON_ONLY = [u for u in LIVE if u not in g]  # no passed state: plan from TR3 state['plan'], judged vs draft paper
for u in SKELETON_ONLY: g[u] = 'TR3'

def first(t, n=None): return " ".join((t or "").split())  # FULL text
_ST = {}
def store_text(run, name, lib):
    if run not in _ST: _ST[run] = sqlite3.connect(f'file:{R}/{run}/store.sqlite?mode=ro', uri=True)
    r = _ST[run].execute(f'SELECT text FROM {lib} WHERE name=? AND text IS NOT NULL ORDER BY version DESC LIMIT 1', (name,)).fetchone()
    return r[0] if r else ''

def load(u):
    d = f'{R}/{g[u]}/units/{u}'; s = json.load(open(d + '/state.json'))
    if u in SKELETON_ONLY:
        pl = s['plan']; dr = s.get('draft') or {}
        if u in OV['core_idea']: pl['core_idea'] = OV['core_idea'][u]['new']
        paper = '(No final paper: this unit is still at the skeleton stage. Draft proof of the preliminary prover:)\n\n' + (dr.get('paper') if isinstance(dr, dict) else str(dr))
        return d, pl, [], paper, s
    pl = s['confirmed']['plan']
    if u in OV['core_idea']: pl['core_idea'] = OV['core_idea'][u]['new']
    app = json.load(open(d + '/appendix.json')) if os.path.exists(d + '/appendix.json') else []
    paper = open(d + '/paper.md').read()
    return d, pl, app, paper, s

_EX = None
def exmap():
    global _EX
    if _EX is None:
        _EX = {}
        for f in glob.glob(R + '/*/units/*/state.json'):
            run, u = f.split('/')[-4], f.split('/')[-2]
            s = json.load(open(f)); th = (s.get('skeleton') or {}).get('original')
            pl = ((s.get('confirmed') or {}).get('plan')) or {}
            live = g.get(u) == run
            if th and pl.get('precise_statement') and (live or th not in _EX):
                _EX[th] = (pl['statement'], pl['precise_statement'])
            for c in pl.get('children') or []:
                if c.get('precise_statement') and c['name'] not in _EX: _EX[c['name']] = (c['statement'], c['precise_statement'])
    return _EX

def store_unit(name):
    r = _c.execute('SELECT unit FROM unit_names WHERE name=?', (name,)).fetchone()
    if not r: return None
    rec = json.loads(_c.execute('SELECT record FROM units WHERE id=?', (r[0],)).fetchone()[0])
    return rec.get('statement', ''), rec.get('precise_statement', '')

_UN = None
def unit_names():
    """Lean names that are a live unit's main result (store unit_names / record theorems), as in named/build_named.py."""
    global _UN
    if _UN is None:
        _UN = {n for n, uu in _c.execute('select name, unit from unit_names') if uu in g}
        for uu, rec in _c.execute('select id, record from units'):
            if uu in g: _UN |= set(json.loads(rec).get('theorems') or [])
    return _UN
_LEV = None
def global_level():
    """Level of an appendix name = max over live units (as named/build_named.py and the long paper); overlay promotions -> 2."""
    global _LEV
    if _LEV is None:
        _LEV = {}
        for uu in LIVE:
            for e in load(uu)[2]: _LEV[e['name']] = max(_LEV.get(e['name'], 0), e['level'])
        for n in OV.get('promote', {}): _LEV[n] = 2
    return _LEV
def prop_name(n):
    return (OV.get('prop_names') or {}).get(n) or (OV.get('promote', {}).get(n) or {}).get('name')

def named_cited(pl, app, shown):
    """Results NAMED elsewhere in the explanation tree that this unit cites (rule of split_apply4): other live units' main
    theorems and named propositions (appendix level 2, incl. overlay promotions). Never level-1 lemmas or level-0 citations."""
    out, seen = [], set(shown)
    UN, LEV = unit_names(), global_level()
    cand = [(a['name'], a.get('statement', '')) for a in app] + [(e['name'], e.get('text', '')) for e in pl['library'] if e['library'] == 'theorems']
    for n, st in cand:
        if n in seen: continue
        if n in UN:
            r = exmap().get(n) or store_unit(n)
            pr = r[1] if r and r[1] else st
            out.append(f'- [{n}] (theorem of another unit, proved there) Precise: {first(pr)}'); seen.add(n)
        elif LEV.get(n) == 2:
            pn = prop_name(n)
            out.append(f'- [{n}] (named proposition' + (f': {pn}' if pn else '') + f', proved) {first(st)}'); seen.add(n)
    return '\n'.join(out)

def lists(pl, app, run):
    for e in pl['library']:
        if not (e.get('text') or '').strip(): e['text'] = store_text(run, e['name'], e['library'])
    ch = '\n'.join(f'- [{c["name"]}] {c["statement"]}\n  Precise: {c["precise_statement"]}' for c in pl['children']) or '(none — this unit is a leaf)'
    for e in pl.get('existing') or []:
        st, pr = exmap().get(e['name']) or store_unit(e['name']) or (e.get('statement', ''), e.get('precise_statement', ''))
        ch += f'\n- [{e["name"]}] (already-established unit, cited) {st}\n  Precise: {pr}'
    th = [e for e in pl['library'] if e['library'] == 'theorems']
    de = [e for e in pl['library'] if e['library'] == 'definitions']
    shown = [c['name'] for c in pl['children']] + [e['name'] for e in pl.get('existing') or []]
    nc = named_cited(pl, app, shown)
    if nc: ch += '\n' + nc
    lib = '\n'.join(f'- [{e["name"]}] {first(e["text"])}' for e in th)
    lib += ''.join(f'\n- [{a["name"]}] (appendix lemma) {first(a.get("statement", ""))}' for a in app)
    defs = '\n'.join(f'- [{e["name"]}] {first(e["text"])}' for e in de)
    return ch, lib or '(none)', defs or '(none)'

def material(u):
    d, pl, app, paper, s = load(u)
    ch, lib, defs = lists(pl, app, g[u])
    head = (f"## Statement\n{pl['statement']}\n\n## Precise statement\n{pl['precise_statement']}\n\n## Core idea\n{pl['core_idea']}\n\n"
            f"## Child units and named results cited (proved, use freely)\n{ch}\n\n## Definitions (meaning of objects)\n{defs}\n")
    real = (f"## Real proof outline (from the method)\n{pl['proof_outline']}\n\n## Final paper of this unit\n{paper}\n\n"
            f"## Library of this unit (NOT shown to the receiver): known results and the unit's own appendix lemmas\n{lib}\n")
    rows = '\n'.join(f'- {r["name"]} ({r["destination"]})' for r in pl['rows'] if r['destination'] in ('shell', 'child_unit', 'existing_unit', 'theorem_library'))
    T = (s.get('skeleton') or {}).get('original', '')
    decls = f"## Lean declarations of this unit\nOriginal theorem (the unit's own proof layer): {T}\nDirect dependencies (name, destination):\n{rows}\n"
    return pl, head, real, decls

def material_app(u): return load(u)[2]
# --- which units to run
covered = {json.loads(l)['unit'] for l in open(ST + '/results_all.jsonl') if not json.loads(l)['leaf']}
CHANGED = ['U0.4.1.1.1.5.2', 'U0.5.1.2.3.1.1', 'U0.5.1.3.2.2.2.2.3', 'U0.5.1.3.2.2.2.2.3.1.1',
           'U0.5.2.1.1.1.1.1.1']  # the 5 partial units of split_apply3
if __name__ == '__main__':
    T1 = open(OUT + '/prompt_receiver.md').read(); J1 = open(OUT + '/prompt_judge.md').read()
    meta = []
    for u in LIVE:
        _, pl, _, _, _ = load(u)
        leaf = not pl['children']
        why = 'nolemma'
        pl, head, real, decls = material(u)
        open(f'{OUT}/prompts/{u}.receiver.md', 'w').write(T1 + '\n\n# MATERIAL\n\n' + head)
        open(f'{OUT}/prompts/{u}.judge.head.md', 'w').write(J1 + '\n\n# UNIT MATERIAL (what the receiver saw)\n\n' + head + '\n\n' + real)
        open(f'{OUT}/prompts/{u}.material.md', 'w').write('# UNIT MATERIAL (what the receiver saw)\n\n' + head + '\n\n' + real + '\n\n' + decls)
        meta.append(dict(unit=u, run=g[u], leaf=leaf, why=why, skeleton_only=u in SKELETON_ONLY, n_children=len(pl['children']), n_appendix=len(material_app(u)), n_lib_theorems=sum(e['library']=='theorems' for e in pl['library']),
                         core_chars=len(pl['core_idea']), outline_chars=len(pl['proof_outline'])))
    json.dump(dict(live=LIVE, run=g, skeleton_only=SKELETON_ONLY, todo=meta), open(OUT + '/units.json', 'w'), indent=1)
    import collections
    print(len(LIVE), len(meta), collections.Counter(m['why'] for m in meta))
