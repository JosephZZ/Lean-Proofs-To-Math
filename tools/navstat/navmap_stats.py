#!/usr/bin/env python3
"""Deterministic navigation-map statistics (read-only on rh-repro). Writes stats.json + units.tsv here.

Task 1: per live unit, own-layer / subtree region size (dominator tree) vs distinct declarations opened
        via navigation commands (splitter, editor, all roles), in the unit's live run.
Task 2: are unit theorems exits of map clusters? pristine (seed map, no pins) vs final TR3 map (pinned).
Needs python >= 3.12 sqlite (store.sqlite uses ->> in its schema).
"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import REPO, WORK  # machine paths: py/rhpaths.py
import collections, glob, json, os, re, sqlite3, statistics, struct

REPO = str(REPO)
RUNS = f'{REPO}/runs'
PRISTINE = f'{REPO}/data/map-compact'          # seed map = target 'compact' map; identical tables to ../gmap/mapv2/index (initial_map)
FINAL = f'{RUNS}/TR3/map'
MANIFEST = f'{WORK}/reader/manifest.json'
OUT = os.path.dirname(os.path.abspath(__file__))
OPEN = {'stmt', 'def', 'proof', 'lib', 'uses', 'usedby', 'unit', 'unfold', 'path'}   # same set as opened.py


def ro(p):
    return sqlite3.connect(f'file:{p}?mode=ro', uri=True)


def exit_flags(mapdir):
    b = open(f'{mapdir}/uses.bin', 'rb').read()
    size, edges = struct.unpack('II', b[:8])
    end = 3 + size + edges + size + 1 + edges
    f = bytearray(b[4 * end:4 * end + size])
    db = ro(f'{mapdir}/index.sqlite')
    for node, flag in db.execute('SELECT id,flag FROM exit_override'):
        f[node] = flag
    return f


def q(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    k = (len(xs) - 1) * p
    lo = int(k); hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def summ(xs):
    xs = [x for x in xs if x is not None]
    return dict(n=len(xs), p10=q(xs, .1), median=q(xs, .5), p90=q(xs, .9)) if xs else dict(n=0)


man = json.load(open(MANIFEST))
names = {}
for r in ('TR1', 'TR2', 'TR3'):
    s = ro(f'{RUNS}/{r}/store.sqlite')
    names[r] = {u: n for n, u in s.execute('SELECT name,unit FROM unit_names')}
live = {u: names[v['run']][u] for u, v in man.items()}
assert len(live) == 113

P = ro(f'{PRISTINE}/index.sqlite')
F = ro(f'{FINAL}/index.sqlite')
byname = dict(P.execute('SELECT name,id FROM decl'))
short = collections.defaultdict(list)
for n, s_, i in P.execute('SELECT name,short,id FROM decl'):
    short[s_].append(i)
kind = dict(P.execute('SELECT id,kind FROM decl'))
project = dict(P.execute('SELECT id,project FROM decl'))
dom = {i: dict(parent=p, start=s_, size=z, lines=l, own=o)
       for i, p, s_, z, l, o in P.execute('SELECT id,parent,start,size,lines,own FROM dom')}
assert dom == {i: dict(parent=p, start=s_, size=z, lines=l, own=o)
               for i, p, s_, z, l, o in F.execute('SELECT id,parent,start,size,lines,own FROM dom')}
node = {u: byname[n] for u, n in live.items()}
assert all(n in dom for n in node.values())


def inside(a, b):  # a strictly inside dom subtree of b
    return a != b and dom[b]['start'] <= dom[a]['start'] < dom[b]['start'] + dom[b]['size']


def subtree_ids(n):
    lo, hi = dom[n]['start'], dom[n]['start'] + dom[n]['size']
    return lo, hi


by_start = {d['start']: i for i, d in dom.items()}


def own_layer(u):
    """Dominator subtree of the unit theorem, pruned at other live unit theorems (as known_subtree)."""
    n = node[u]
    inner = [m for v, m in node.items() if v != u and inside(m, n)]
    maximal = [m for m in inner if not any(inside(m, k) for k in inner if k != m)]
    return (dom[n]['size'] - sum(dom[m]['size'] for m in maximal),
            dom[n]['lines'] - sum(dom[m]['lines'] for m in maximal), maximal)


def descendants(u):
    out, st = [], list(man[u]['children'])
    while st:
        v = st.pop(); out.append(v); st.extend(man[v]['children'])
    return out


def resolve(a):
    if a in byname:
        return byname[a]
    if a in live:            # 'unit U0.x' by unit id
        return byname[live[a]]
    c = short.get(a, [])
    return c[0] if len(c) == 1 else None


# ---- opened declarations per (run, unit, role)
opened = collections.defaultdict(lambda: collections.defaultdict(set))
unresolved = collections.Counter()
for f in glob.glob(f'{RUNS}/TR*/units/*/nav-*.json'):
    ud = os.path.dirname(f); u = ud.split('/')[-1]; run = ud.split('/')[-3]
    m = re.match(r'nav-(\d+)-(\d+)\.json', os.path.basename(f))
    if not m:
        continue
    cs = glob.glob(f'{ud}/call-{m.group(1)}-*-{m.group(2)}.json')
    role = re.sub(r'call-\d+-(.*)-\d+\.json', r'\1', os.path.basename(cs[0])) if cs else '?'
    try:
        d = json.load(open(f))
    except Exception:
        continue
    for c in d:
        a = c.get('args') or []
        if a and a[0] in OPEN:
            for n in a[1:]:
                i = resolve(n)
                if i is None:
                    unresolved[(run, u)] += 1
                else:
                    opened[(run, u)][role].add(i)

rows = []
for u in sorted(live, key=lambda x: [int(t) for t in x[1:].split('.')]):
    run = man[u]['run']; n = node[u]
    own_n, own_l, pruned = own_layer(u)
    sub_n, sub_l = dom[n]['size'], dom[n]['lines']
    desc = descendants(u)
    desc_outside = [v for v in desc if not inside(node[v], n)]
    lo, hi = subtree_ids(n)
    heads = [n] + [node[v] for v in desc]
    maxh = [h for h in heads if not any(inside(h, k) for k in heads if k != h)]
    ug_n = sum(dom[h]['size'] for h in maxh); ug_l = sum(dom[h]['lines'] for h in maxh)
    o = opened.get((run, u), {})
    sets = dict(splitter=o.get('splitter', set()), editor=o.get('editor', set()),
                all=set().union(*o.values()) if o else set())
    row = dict(unit=u, run=run, theorem=live[u], depth=u.count('.'), own_decls=own_n, own_lines=own_l,
               subtree_decls=sub_n, subtree_lines=sub_l, unitgraph_subtree_decls=ug_n, unitgraph_subtree_lines=ug_l, child_units_pruned=len(pruned),
               desc_units=len(desc), desc_units_outside_dom_subtree=len(desc_outside),
               has_nav=bool(o), unresolved_args=unresolved.get((run, u), 0))
    for r, s_ in sets.items():
        ins = sum(1 for i in s_ if i in dom and lo <= dom[i]['start'] < hi)
        ino = sum(1 for i in s_ if i in dom and lo <= dom[i]['start'] < hi
                  and not any(dom[m]['start'] <= dom[i]['start'] < dom[m]['start'] + dom[m]['size'] for m in pruned))
        row[f'opened_{r}_in_own'] = ino
        row[f'{r}_in_own_per_own'] = ino / own_n
        row[f'{r}_in_subtree_per_subtree'] = ins / sub_n
        row[f'opened_{r}'] = len(s_)
        row[f'opened_{r}_in_subtree'] = ins
        row[f'{r}_per_own'] = len(s_) / own_n if s_ else (0.0 if o else None)
        row[f'{r}_per_subtree'] = len(s_) / sub_n if s_ else (0.0 if o else None)
        row[f'{r}_per_unitgraph_subtree'] = len(s_) / ug_n if s_ else (0.0 if o else None)
    rows.append(row)


def block(rs):
    out = dict(units=len(rs), units_with_nav=sum(r['has_nav'] for r in rs),
               own_decls=summ([r['own_decls'] for r in rs]), subtree_decls=summ([r['subtree_decls'] for r in rs]),
               own_lines=summ([r['own_lines'] for r in rs]), subtree_lines=summ([r['subtree_lines'] for r in rs]),
               unitgraph_subtree_decls=summ([r['unitgraph_subtree_decls'] for r in rs]),
               unitgraph_subtree_lines=summ([r['unitgraph_subtree_lines'] for r in rs]),
               units_with_desc_outside_dom_subtree=sum(r['desc_units_outside_dom_subtree'] > 0 for r in rs))
    for role in ('splitter', 'editor', 'all'):
        rr = [r for r in rs if r['has_nav']]
        out[role] = dict(opened=summ([r[f'opened_{role}'] for r in rr]),
                         opened_in_subtree=summ([r[f'opened_{role}_in_subtree'] for r in rr]),
                         opened_in_own=summ([r[f'opened_{role}_in_own'] for r in rr]),
                         in_own_per_own=summ([r[f'{role}_in_own_per_own'] for r in rr]),
                         in_subtree_per_subtree=summ([r[f'{role}_in_subtree_per_subtree'] for r in rr]),
                         per_own=summ([r[f'{role}_per_own'] for r in rr]),
                         per_subtree=summ([r[f'{role}_per_subtree'] for r in rr]),
                         per_unitgraph_subtree=summ([r[f'{role}_per_unitgraph_subtree'] for r in rr]),
                         zero_opened_units=sum(r[f'opened_{role}'] == 0 for r in rr))
    return out


def dband(d):
    return '0-2' if d <= 2 else '3-4' if d <= 4 else '5-6' if d <= 6 else '7+'


task1 = dict(overall=block(rows),
             by_depth={b: block([r for r in rows if dband(r['depth']) == b]) for b in ('0-2', '3-4', '5-6', '7+')},
             by_exact_depth={d: block([r for r in rows if r['depth'] == d]) for d in sorted({r['depth'] for r in rows})})

# ---- Task 2
closure = set(dom)
fp, ff = exit_flags(PRISTINE), exit_flags(FINAL)
raw_kind_p = dict(P.execute('SELECT id,kind FROM raw_unit'))
pr_exits = [json.loads(e) for (e,) in P.execute('SELECT exits FROM raw_unit')]
pr_members = collections.Counter(r for (r,) in P.execute('SELECT raw FROM dom'))
fin_exits = set()
for (e,) in F.execute('SELECT exits FROM raw_unit'):
    fin_exits |= set(json.loads(e))
fin_members = collections.Counter(r for (r,) in F.execute('SELECT raw FROM dom'))
fin_raw_of = dict(F.execute('SELECT id,raw FROM dom'))
disp_p = dict(P.execute('SELECT id,unit FROM membership'))
disp_f = dict(F.execute('SELECT id,unit FROM membership'))
forced = set(i for (i,) in F.execute('SELECT id FROM forced_exit'))
pinlog = collections.Counter((k, a) for k, a in F.execute('SELECT kind,action FROM pin_log'))

U = set(node.values())
thm = {i for i in closure if kind[i] == 'thm'}
thm_proj = {i for i in thm if project[i] == 1}


def frac(pred, pop):
    pop = list(pop)
    k = sum(1 for i in pop if pred(i))
    return dict(k=k, n=len(pop), frac=round(k / len(pop), 4) if pop else None)


def measures(pop):
    return dict(
        pristine_exit_flag=frac(lambda i: fp[i] == 1, pop),
        pristine_raw_kind_unit_top=frac(lambda i: raw_kind_p[i] in ('unit', 'root'), pop),
        dom_subtree_gt1=frac(lambda i: dom[i]['size'] > 1, pop),
        dom_subtree_ge10=frac(lambda i: dom[i]['size'] >= 10, pop),
        dom_subtree_ge300_lines=frac(lambda i: dom[i]['lines'] >= 300, pop),
        pristine_display_head=frac(lambda i: disp_p[i] == i, pop),
        final_exit_flag_FORCED=frac(lambda i: ff[i] == 1, pop),
        final_display_head_FORCED=frac(lambda i: disp_f[i] == i, pop),
    )


task2 = dict(
    facts=dict(
        pristine_map=PRISTINE, final_map=FINAL,
        pristine_raw_units=len(pr_exits), pristine_raw_units_with_gt1_exit=sum(len(e) > 1 for e in pr_exits),
        pristine_raw_units_with_gt1_member=sum(c > 1 for c in pr_members.values()),
        pristine_exit_flag_count_in_closure=sum(fp[i] for i in closure), closure=len(closure),
        final_raw_units=len(fin_members), final_raw_units_with_gt1_member=sum(c > 1 for c in fin_members.values()),
        final_nonexit_in_closure=sum(1 for i in closure if ff[i] == 0),
        forced_exit_rows=len(forced), pin_log=dict((f'{k}/{a}', c) for (k, a), c in pinlog.items()),
        unit_theorems_in_forced_exit=len(U & forced),
    ),
    unit_theorems=measures(U),
    all_closure=measures(closure),
    closure_theorems=measures(thm),
    closure_project_theorems=measures(thm_proj),
    closure_theorems_excl_units=measures(thm - U),
)

json.dump(dict(task1=task1, task2=task2, units=rows), open(f'{OUT}/stats.json', 'w'), indent=1)
with open(f'{OUT}/units.tsv', 'w') as fh:
    keys = list(rows[0])
    fh.write('\t'.join(keys) + '\n')
    for r in rows:
        fh.write('\t'.join(str(r[k]) for k in keys) + '\n')
print(json.dumps(task1['overall']))
for b, v in task1['by_depth'].items():
    print(b, v['units'], v['units_with_nav'], 'own', v['own_decls'], 'sub', v['subtree_decls'])
    for role in ('splitter', 'editor', 'all'):
        print('  ', role, 'opened', v[role]['opened'], 'per_own', v[role]['per_own'], 'per_sub', v[role]['per_subtree'], 'per_ug', v[role]['per_unitgraph_subtree'])
