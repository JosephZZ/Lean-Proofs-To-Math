"""Local k-exit grouping rules extracted from the initial map build."""
import collections
import heapq

from layout import CAP

WIDE = None

def merge(a, b):
    if a is WIDE or b is WIDE:
        return WIDE
    u = a | b
    return WIDE if len(u) > CAP else u

def consumer_sets(order, kids, direct, sib, pinned):
    """Seed pinned exits and stop propagation across citations to them."""
    CC, TOPS = {}, {}              # p -> {child: frozenset|None}, p -> list of tops
    n_anom = 0
    for p in order:
        ks = kids.get(p)
        if not ks:
            continue
        if len(ks) == 1:
            TOPS[p] = [ks[0]]; CC[p] = {ks[0]: frozenset(ks)}
            continue
        succ = sib.get(p, {})
        tops = sorted(direct.get(p, ()))
        if not tops:
            indeg = collections.Counter(y for x in succ for y in succ[x])
            tops = sorted(c for c in ks if indeg[c] == 0) or sorted(ks)
        tops = sorted(set(tops) | pinned.intersection(ks))
        cm = {t: frozenset([t]) for t in tops}
        dq = collections.deque(tops)
        inq = set(tops)
        while dq:
            x = dq.popleft(); inq.discard(x)
            cx = cm[x]
            for y in succ.get(x, ()):
                if y in pinned:
                    continue
                old = cm.get(y, frozenset())
                new = merge(old, cx)
                if old is WIDE:
                    continue
                if new is WIDE or new != old:
                    cm[y] = new
                    if y not in inq:
                        dq.append(y); inq.add(y)
        for c in ks:
            if c not in cm:
                n_anom += 1; cm[c] = frozenset()        # unreachable from tops (should not happen)
        TOPS[p] = tops; CC[p] = cm
    return CC, TOPS, n_anom

def agglomerate(p, K, tau, consumers, tops, TOT):
    cm = consumers[p]
    tops = tops[p]
    grp = {t: i for i, t in enumerate(tops)}
    members = {i: frozenset([t]) for i, t in enumerate(tops)}
    if K > 1 and len(tops) > 1:
        wt = collections.defaultdict(int)
        for s, c in cm.items():
            if c is not WIDE and 2 <= len(c) <= K:
                wt[c] += TOT[s]
        cl = [(c, w) for c, w in wt.items() if w > 0]
        touched = collections.defaultdict(set)
        pg = collections.defaultdict(int)
        for ci, (c, w) in enumerate(cl):
            for t in c:
                touched[grp[t]].add(ci)
            gs = {grp[t] for t in c}
            if len(gs) == 2:
                a, b = sorted(gs)
                pg[(a, b)] += w
        heap = [(-w, a, b) for (a, b), w in pg.items()]
        heapq.heapify(heap)
        nxt = len(tops)
        while heap:
            ng, a, b = heapq.heappop(heap)
            if a not in members or b not in members or pg.get((a, b)) != -ng:
                continue
            if -ng < tau:
                break
            if len(members[a]) + len(members[b]) > K:
                continue
            m = nxt; nxt += 1
            members[m] = members.pop(a) | members.pop(b)
            for t in members[m]:
                grp[t] = m
            touched[m] = touched.pop(a) | touched.pop(b)
            acc = collections.defaultdict(int)
            for ci in touched[m]:
                c, w = cl[ci]
                gs = {grp[t] for t in c}
                if len(gs) == 2:
                    gs.discard(m)
                    (x,) = gs
                    acc[x] += w
            for x, w in acc.items():
                if len(members[m]) + len(members[x]) <= K:
                    pg[(m, x)] = w
                    heapq.heappush(heap, (-w, m, x))
    cont = collections.defaultdict(list)       # gid -> non-top members
    shared = []
    topset = set(tops)
    for s, c in cm.items():
        if s in topset:
            continue
        if c is not WIDE and c:
            gs = {grp[t] for t in c}
            if len(gs) == 1:
                cont[next(iter(gs))].append(s); continue
        shared.append(s)
    units = []
    for gid, ex in members.items():
        ex = sorted(ex)
        units.append((ex, ex + sorted(cont.get(gid, ())), sorted(cont.get(gid, ()))))
    # tops that are also consumed by other groups are still members (free citations); nothing to do.
    return units, shared

