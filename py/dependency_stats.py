"""Compute rooted dominators from the packed graph and cache them per run."""
from array import array
import fcntl
from functools import lru_cache
import heapq
import json
from time import perf_counter

from nav import compact

CACHE_VERSION = 1
CHAIN_LIMIT = 16
EXCLUSIVE_LIMIT = 15


def dominators(proof, root):
    """Lengauer–Tarjan over DFS numbers, with 0 reserved for unreachable nodes."""
    forward, reverse = proof.offsets
    edges, users = proof.edges
    number = array('I', [0]) * (len(forward) - 1)
    vertices = array('I', [0, root])
    parent = array('I', [0, 0])
    number[root] = 1
    stack = [(root, iter(proof.neighbors(root)))]
    while stack:
        node, targets = stack[-1]
        target = next(targets, None)
        if target is None:
            stack.pop()
        elif not number[target]:
            number[target] = len(vertices)
            vertices.append(target)
            parent.append(number[node])
            stack.append((target, iter(edges[forward[target]:forward[target + 1]])))

    count = len(vertices)
    semi = array('I', range(count))
    best = array('I', semi)
    ancestor = array('I', [0]) * count
    idom = array('I', ancestor)
    bucket = array('I', ancestor)
    sibling = array('I', ancestor)
    path = []

    def evaluate(node):
        while ancestor[ancestor[node]]:
            path.append(node)
            node = ancestor[node]
        while path:
            child = path.pop()
            if semi[best[node]] < semi[best[child]]:
                best[child] = best[node]
            ancestor[child] = ancestor[node]
            node = child
        return best[node]

    for node in range(count - 1, 1, -1):
        vertex = vertices[node]
        candidate = node
        for predecessor in users[reverse[vertex]:reverse[vertex + 1]]:
            other = number[predecessor]
            if other:
                if other > node:
                    other = semi[evaluate(other)]
                if other < candidate:
                    candidate = other
        semi[node] = candidate
        sibling[node] = bucket[candidate]
        bucket[candidate] = node
        up = parent[node]
        ancestor[node] = up
        member = bucket[up]
        bucket[up] = 0
        while member:
            other = evaluate(member)
            idom[member] = other if semi[other] < semi[member] else up
            member = sibling[member]
    for node in range(2, count):
        if idom[node] != semi[node]:
            idom[node] = idom[idom[node]]
    return vertices, idom, number


def summarize(proof, root):
    started = perf_counter()
    vertices, idom, number = dominators(proof, root)
    count = len(vertices)
    lines = array('Q', [0]) * count
    # Only the per-declaration line weights are inputs from this table.
    for vertex, own in proof.query('SELECT id,own FROM dom WHERE own>0'):
        if node := number[vertex]:
            lines[node] = own
    root_lines = lines[1]
    for node in range(count - 1, 1, -1):
        lines[idom[node]] += lines[node]

    # Follow the unique branch containing a strict majority of the root's
    # lines. Include nearby forks whose immediate dominators are on the chain.
    bulk = lines
    if lines[1] == root_lines:
        bulk = array('I', [1]) * count
        for node in range(count - 1, 1, -1):
            bulk[idom[node]] += bulk[node]
        root_lines = 1
    majority = (bulk[1] - root_lines) // 2
    heavy = {idom[node]: node for node in range(2, count) if bulk[node] > majority}
    chain = []
    parent = 1
    while True:
        dependencies = proof.neighbors(vertices[parent])
        node = heavy.get(parent)
        if node is None and len(dependencies) == 1:
            child = number[dependencies[0]]
            if idom[child] == parent:
                node = child
        if node is None:
            break
        # At a small fork, report the direct branches at the same depth.
        branches = sorted({number[target] for target in dependencies
                           if idom[number[target]] == parent} | {node}, key=vertices.__getitem__)
        if len(branches) > 3:
            branches = [node]
        if len(chain) + len(branches) > CHAIN_LIMIT:
            break
        chain.extend((vertices[child], vertices[parent], lines[child]) for child in branches)
        parent = node

    largest = heapq.nlargest(EXCLUSIVE_LIMIT, range(2, count),
                             key=lambda node: (lines[node], -vertices[node]))
    summary = dict(chain=chain, exclusive=[(vertices[node], lines[node]) for node in largest],
                   declarations=count - 1, seconds=round(perf_counter() - started, 3))
    return summary, (vertices, idom, lines)


def cached_summary(proof, root, cache):
    if cache is None:
        return summarize(proof, root)[0]
    cache.mkdir(parents=True, exist_ok=True)
    path = cache_path(proof, root, cache)
    try:
        with path.open('rb') as stream:
            return json.loads(stream.readline())
    except FileNotFoundError:
        pass
    with path.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if path.exists():
            with path.open('rb') as stream:
                return json.loads(stream.readline())
        summary, tree = summarize(proof, root)
        temporary = path.with_suffix('.tmp')
        with temporary.open('wb') as stream:
            stream.write(json.dumps(summary, separators=(',', ':')).encode() + b'\n')
            for values in tree:
                values.tofile(stream)
        temporary.replace(path)
    return summary


def cache_path(proof, root, cache):
    return cache / f'{CACHE_VERSION}-{proof.graph_key}-{root}.bin'


def read_dominator_tree(path):
    vertices, idom = array('I'), array('I')
    with path.open('rb') as stream:
        count = json.loads(stream.readline())['declarations'] + 1
        vertices.fromfile(stream, count)
        idom.fromfile(stream, count)
    return vertices, idom


def exclusive_sizes(proof, root, nodes, cache):
    """Return exclusive source-line counts for selected nodes under the run root."""
    cached_summary(proof, root, cache)
    vertices, lines = array('I'), array('Q')
    with cache_path(proof, root, cache).open('rb') as stream:
        count = json.loads(stream.readline())['declarations'] + 1
        vertices.fromfile(stream, count)
        stream.seek(vertices.itemsize * count, 1)  # Skip immediate dominators.
        lines.fromfile(stream, count)
    return {node: size for node, size in zip(vertices, lines) if node in nodes}


def dominator_members(vertices, idom, heads, exclude=()):
    included = bytearray(len(vertices))
    # A strict dominator always precedes the declaration in DFS order.
    for index in range(1, len(vertices)):
        node = vertices[index]
        if node not in exclude:
            included[index] = included[idom[index]] or node in heads
    return included


def dominated_declarations(proof, root, head, cache, *, exclude=()):
    """Return the run-root dominator subtree, pruning any excluded branches."""
    cached_summary(proof, root, cache)
    vertices, idom = read_dominator_tree(cache_path(proof, root, cache))
    if head not in vertices:
        raise ValueError(f'{proof.label(head)} is outside the run dependency graph')
    included = dominator_members(vertices, idom, {head}, exclude)
    return [vertex for vertex, member in zip(vertices, included) if member]


def declaration_names(proof, nodes):
    for start in range(0, len(nodes), 800):
        batch = nodes[start:start + 800]
        yield from (name for name, in proof.query(
            f"SELECT name FROM decl WHERE id IN ({','.join('?' for _ in batch)})", *batch))


def known_subtree(proof, db, name, cache):
    bindings = dict(db.execute('SELECT unit,name FROM unit_names'))
    root, head = (proof.resolve(value) for value in (bindings['U0'], name))
    owner = next(uid for uid, other in bindings.items() if other == name)
    withdrawn = {uid for uid, in db.execute("""
        SELECT id FROM units WHERE status='withdrawn' AND record->>'withdrawn_by'=?
    """, (owner,))}
    protected = {proof.resolve(other): other for uid, other in bindings.items()
                 if uid != owner and uid not in withdrawn}
    nodes = dominated_declarations(proof, root, head, cache)
    inside = protected.keys() & set(nodes)
    if inside:
        nodes = dominated_declarations(proof, root, head, cache, exclude=inside)
    return list(declaration_names(proof, [node for node in nodes if node != head])), sorted(
        protected[node] for node in inside)


@lru_cache(maxsize=16)
def count_parked(path, heads, boundaries):
    return parked_declarations(*read_dominator_tree(path), heads, boundaries)


def parked_declarations(vertices, idom, heads, boundaries):
    # Track the claim covering each declaration so a withdrawn unit only
    # stops protecting its subtree from the claim that withdrew it.
    boundaries = dict(boundaries)
    owners = array('I', [0]) * len(vertices)
    count = 0
    for index in range(1, len(vertices)):
        node = vertices[index]
        if node in heads:
            owner = index
        else:
            owner = owners[idom[index]]
            if not owner or boundaries.get(node, vertices[owner]) != vertices[owner]:
                continue
        owners[index] = owner
        count += 1
    return count


def known_progress(db, proof=None, cache=None):
    parked = dict(db.execute("""
        SELECT id,name FROM units JOIN unit_names ON unit=id WHERE status='claimed_known'
    """))
    confirmed, = db.execute("SELECT count(*) FROM units WHERE status IN ('known_confirmed','known')").fetchone()
    folded, = db.execute('SELECT count(*) FROM known_folds').fetchone()
    withdrawn, = db.execute("SELECT count(*) FROM units WHERE status='withdrawn'").fetchone()
    declarations = len(parked)
    if parked and proof is not None:
        root, = db.execute("SELECT name FROM unit_names WHERE unit='U0'").fetchone()
        root = proof.resolve(root)
        parked_nodes = {uid: proof.resolve(name) for uid, name in parked.items()}
        heads = frozenset(parked_nodes.values())
        boundaries = frozenset((proof.resolve(name), parked_nodes.get(owner)) for name, owner in db.execute("""
            SELECT name, CASE WHEN status='withdrawn' THEN record->>'withdrawn_by' END
            FROM units JOIN unit_names ON unit=id WHERE status<>'claimed_known'
        """))
        if cache is None:
            vertices, idom, _ = dominators(proof, root)
            declarations = parked_declarations(vertices, idom, heads, boundaries)
        else:
            cached_summary(proof, root, cache)
            declarations = count_parked(cache_path(proof, root, cache), heads, boundaries)
    return len(parked), declarations, confirmed, folded, withdrawn


def known_progress_lines(parked, declarations, confirmed, folded, withdrawn):
    return [f'claimed_known (unconfirmed): {parked} units, {declarations} declarations parked',
            f'known_confirmed (cited, confirmed): {confirmed} units',
            f'known (cited): {folded} declarations folded',
            f'withdrawn: {withdrawn} units']


def restructure_progress(db):
    """Deduped units are covered by reference to their duplicate, like an existing_unit row."""
    counts = dict(db.execute("""
        SELECT CASE WHEN record->>'kind'='section' THEN 'section' ELSE status END, count(*) FROM units
        WHERE status IN ('deduped','merged') OR record->>'kind'='section' GROUP BY 1
    """))
    return counts.get('deduped', 0), counts.get('merged', 0), counts.get('section', 0)


def restructure_progress_lines(deduped, merged, sections):
    if not (deduped or merged or sections):
        return []
    return [f'deduped (covered by reference): {deduped} units',
            f'merged into a parent layer: {merged} units',
            f'section nodes: {sections}']


def render(proof, stats, store, db, presentation=None, cache=None):
    candidates = {}

    def fields(node, exclusive):
        if node not in candidates:
            name, kind, file, owner, own = proof.query('''
                SELECT d.name,d.kind,d.file,m.unit,coalesce(dom.own,0)
                FROM decl d LEFT JOIN membership m USING(id) LEFT JOIN dom USING(id)
                WHERE d.id=?
            ''', node).fetchone()
            module = proof.label(owner) if owner is not None else (
                file.removesuffix('.lean').replace('/', '.') if file else '—')
            fan_in = len(proof.neighbors(node, reverse=True))
            annotation = compact(store.annotate(name, db)['annotation'])
            candidates[node] = (name, kind, module, str(own), str(exclusive), str(fan_in), annotation)
        return candidates[node]

    header = 'Lean name | Kind | Module | Lines | Exclusive lines | Fan-in | Annotation'

    def lines(entries, chain=False):
        rows = []
        for entry in entries:
            node, *rest, total = entry
            columns = fields(node, total)
            row = dict(name=columns[0], unit=columns[2], columns=columns)
            if chain:
                row['dominator'] = proof.label(rest[0])
            rows.append(row)
        if presentation is not None:
            rows = presentation.listing(rows)
        for row in rows:
            if 'display' in row:
                suffix = ' (provisional)' if row['provisional'] else ''
                yield ' '.join(filter(None, (row['display'] + suffix, row.get('target_binding'))))
            else:
                *columns, annotation = row['columns']
                details = [annotation, row.get('binding')]
                if row.get('unit_binding') and row['unit'] != row['name']:
                    details.append(f"{row['unit']} {row['unit_binding']}")
                if chain:
                    columns.insert(0, row['dominator'])
                    if row.get('dominator_binding') and row['dominator'] not in {row['name'], row['unit']}:
                        details.append(f"{row['dominator']} {row['dominator_binding']}")
                yield ' | '.join((*columns, ' '.join(filter(None, details))))
            for key in ('notes', 'unit_notes', 'dominator_notes', 'target_notes'):
                yield from row.get(key, ())

    output = ['Dependency statistics', 'Dominator chain and branches', f'Immediate dominator | {header}']
    output.extend(lines(stats['chain'], chain=True))
    output.extend(['Exclusive size', header])
    output.extend(lines(stats['exclusive']))
    progress = known_progress(db, proof, cache)
    if any(progress):
        output.extend(known_progress_lines(*progress))
    output.extend(restructure_progress_lines(*restructure_progress(db)))
    return '\n'.join(output)
