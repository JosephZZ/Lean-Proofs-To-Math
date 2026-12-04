"""Coverage buckets over the run-root dominator tree, and exclusive pending sizes for the queue.

Every closure declaration is attributed to its nearest dominating unit head (or theorem-library /
bookkeeping row).  One pass yields both the coverage buckets and, for each pending unit, the lines
it dominates exclusively: lines not dominated by any other unit or summarized row below it.
"""
import argparse
from array import array
from contextlib import closing
import datetime
import json
import sqlite3
import sys
import threading
import time

import dependency_stats as ds
import nav
from rebuild import BASE

import target
ROOT = target.ROOT
SIZES_FILE = 'queue_sizes.json'
REFRESH_SECONDS = 20 * 60

# Bucket tags.  COVERED = library + both cited kinds + deduped.
OTHER, PENDING, LIBRARY, CITED_UNCONFIRMED, CITED_CONFIRMED, DEDUPED, WITHDRAWN = range(7)
ESTABLISHED = 7  # head marker only: a done or merged unit stops a pending subtree
COVERED_TAGS = (LIBRARY, CITED_CONFIRMED, CITED_UNCONFIRMED, DEDUPED)
LABELS = {OTHER: 'decomposed or shared',
          LIBRARY: 'summarized via theorem library / bookkeeping',
          CITED_CONFIRMED: 'cited, confirmed',
          CITED_UNCONFIRMED: 'cited, unconfirmed or differing form',
          DEDUPED: 'deduped (covered by reference)',
          WITHDRAWN: 'withdrawn (not under a citation or duplicate)',
          PENDING: 'still pending under queued/paused units'}
STATUS_TAGS = {'claimed_known': CITED_UNCONFIRMED, 'known_confirmed': CITED_CONFIRMED,
               'known': CITED_CONFIRMED, 'deduped': DEDUPED}
# Head priority when one declaration heads several categories (pending first, as before).
PRIORITY = (PENDING, WITHDRAWN, DEDUPED, CITED_CONFIRMED, CITED_UNCONFIRMED, ESTABLISHED, LIBRARY)


def read_json(path):
    with open(path) as stream:
        return json.load(stream)


def classify(run, db):
    """Return unit rows (uid, theorem, tag) and the theorem-library / bookkeeping names."""
    records = {uid: (status, json.loads(record)) for uid, status, record in db.execute(
        'SELECT id,status,record FROM units')}

    def withdrawn_tag(uid, seen=()):
        owner = records[uid][1].get('withdrawn_by')
        if owner not in records or owner in seen:
            return WITHDRAWN
        status = records[owner][0]
        if status == 'withdrawn':
            return withdrawn_tag(owner, (*seen, uid))
        return STATUS_TAGS.get(status, WITHDRAWN)

    units, library = [], set()
    for uid, (status, record) in records.items():
        if record.get('kind') == 'section':  # V2-R section node: no Lean entry
            continue
        theorem = record['theorems'][0]
        stage = None
        state_path = run / 'units' / uid / 'state.json'
        if status in STATUS_TAGS:
            tag = STATUS_TAGS[status]
        elif status == 'withdrawn':
            tag = withdrawn_tag(uid)  # a claim's withdrawn descendants count with the claim
        elif status == 'merged':
            tag = ESTABLISHED  # its layer counts toward merged_into's own layer
        else:
            state = read_json(state_path) if state_path.exists() else {}
            stage = state.get('stage')
            tag = ESTABLISHED if stage == 'done' else PENDING
            if stage == 'done':
                plan = state.get('approved_plan') or state.get('plan') or {}
                library.update(row['name'] for row in plan.get('rows', [])
                               if row.get('destination') in ('theorem_library', 'bookkeeping'))
        units.append((uid, theorem, tag))
    return units, library


def own_lines(proof, number, count):
    lines = array('Q', [0]) * count
    for vertex, own in proof.query('SELECT id,own FROM dom WHERE own>0'):
        if node := number[vertex]:
            lines[node] = own
    return lines


def analyze(run, proof, db, tree=None):
    """Coverage buckets and exclusive pending sizes for one run snapshot."""
    root = proof.resolve(ROOT)
    vertices, idom, number = tree or ds.dominators(proof, root)
    count = len(vertices)
    lines = own_lines(proof, number, count)
    units, library = classify(run, db)

    def node(name):
        try:
            return number[proof.resolve(name)]
        except Exception:
            return 0

    rank = {tag: index for index, tag in enumerate(PRIORITY)}
    heads = {}  # DFS index -> (rank, tag, owner)
    owners = [None]  # owner 0: none
    for uid, theorem, tag in units:
        if k := node(theorem):
            owners.append(uid)
            entry = (rank[tag], tag, len(owners) - 1)
            heads[k] = min(heads.get(k, entry), entry)
    for name in library:
        if k := node(name):
            heads[k] = min(heads.get(k, (rank[LIBRARY], LIBRARY, 0)), (rank[LIBRARY], LIBRARY, 0))

    tag = bytearray(count)
    owner = array('I', [0]) * count
    for k in range(1, count):  # vertices are in DFS order, idom[k] < k
        parent = idom[k] if k > 1 else 0
        if k in heads:
            _, mark, owner[k] = heads[k]
            # An established unit is transparent for buckets but stops a pending subtree.
            tag[k] = (OTHER if tag[parent] == PENDING else tag[parent]) if mark == ESTABLISHED else mark
        else:
            tag[k], owner[k] = tag[parent], owner[parent]

    bucket_lines, bucket_decls = [0] * 7, [0] * 7
    size_lines, size_decls = [0] * len(owners), [0] * len(owners)
    for k in range(1, count):
        t = tag[k]
        bucket_lines[t] += lines[k]
        bucket_decls[t] += 1
        if t == PENDING:
            size_lines[owner[k]] += lines[k]
            size_decls[owner[k]] += 1
    pending = [uid for uid, _, t in units if t == PENDING]
    sizes = {uid: [0, 0] for uid in pending}
    for index, uid in enumerate(owners):
        if uid in sizes and size_decls[index]:
            sizes[uid] = [size_lines[index], size_decls[index]]
    total_lines, total_decls = sum(bucket_lines), count - 1
    covered = [sum(bucket_lines[t] for t in COVERED_TAGS), sum(bucket_decls[t] for t in COVERED_TAGS)]
    counts = {}
    for uid, _, t in units:
        counts[t] = counts.get(t, 0) + 1
    statuses = dict(db.execute('SELECT status,count(*) FROM units GROUP BY 1'))
    # DONE: closure code that no pending unit can still reach. Traversal starts at pending
    # entries and stops at entries of non-pending units and at library/bookkeeping names,
    # whose code is already handled there.
    def vertex(name):
        try:
            return proof.resolve(name)
        except Exception:
            return None
    stop = {v for _, theorem, t in units if t != PENDING if (v := vertex(theorem)) is not None}
    stop |= {v for name in library if (v := vertex(name)) is not None}
    seen = bytearray(len(number))
    stack = []
    for _, theorem, t in units:
        if t == PENDING and (v := vertex(theorem)) is not None and not seen[v]:
            seen[v] = 1
            stack.append(v)
    while stack:
        v = stack.pop()
        for w in proof.neighbors(v):
            if not seen[w] and w not in stop:
                seen[w] = 1
                stack.append(w)
    reach_lines = reach_decls = 0
    for v in range(len(seen)):
        if seen[v] and (k := number[v]):
            reach_lines += lines[k]
            reach_decls += 1
    done = [total_lines - reach_lines, total_decls - reach_decls]
    return dict(total=[total_lines, total_decls], covered=covered, done=done,
                buckets={LABELS[t]: [bucket_lines[t], bucket_decls[t]] for t in LABELS},
                units={'established or merged': counts.get(ESTABLISHED, 0), 'pending': counts.get(PENDING, 0),
                       'cited, confirmed': statuses.get('known_confirmed', 0) + statuses.get('known', 0),
                       'cited, unconfirmed or differing form': statuses.get('claimed_known', 0),
                       'deduped': statuses.get('deduped', 0), 'withdrawn': statuses.get('withdrawn', 0)},
                library_names=len(library), sizes=sizes)


def percent(part, whole):
    return 100 * part / whole if whole else 0.0


def done_line(result):
    (lines, decls), (total, total_decls) = result['done'], result['total']
    return (f'DONE {lines:,} lines ({percent(lines, total):.1f}%)  '
            f'{decls:,} decls ({percent(decls, total_decls):.1f}%)  '
            '[no pending unit can still reach it]')


def covered_line(result):
    (lines, decls), (total, total_decls) = result['covered'], result['total']
    return (f'COVERED {lines:,} lines ({percent(lines, total):.1f}%)  '
            f'{decls:,} decls ({percent(decls, total_decls):.1f}%)  '
            '[library/bookkeeping + cited + deduped]')


def report_lines(result):
    total, total_decls = result['total']
    rows = [f'closure: {total_decls:,} declarations, {total:,} lines',
            done_line(result),
            covered_line(result),
            'units: ' + ', '.join(f'{name} {value}' for name, value in result['units'].items())]
    for name, (lines, decls) in result['buckets'].items():
        rows.append(f'{name:48s} {lines:>12,} lines ({percent(lines, total):5.1f}%)  '
                    f'{decls:>9,} decls ({percent(decls, total_decls):5.1f}%)')
    return rows


# ----------------------------------------------------------- queue cache

def open_store(run):
    return closing(sqlite3.connect((run / 'store.sqlite').resolve().as_uri() + '?mode=ro', uri=True))


def compute(run, proof=None):
    """Analyze a run read-only; open the run's map unless one is given."""
    if proof is None:
        index = run / 'map' if (run / 'map' / 'uses.bin').exists() else None
        with nav.open_map(allow_lean=False, index=index) as proof:
            return compute(run, proof)
    with open_store(run) as db:
        db.execute('BEGIN')  # one consistent snapshot
        return analyze(run, proof, db)


def write_sizes(run, result):
    data = dict(computed_at=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
                total=result['total'], covered=result['covered'], buckets=result['buckets'],
                sizes=result['sizes'])
    temporary = run / (SIZES_FILE + '.tmp')
    temporary.write_text(json.dumps(data, separators=(',', ':')))
    temporary.replace(run / SIZES_FILE)
    return data


def read_sizes(run):
    try:
        data = read_json(run / SIZES_FILE)
    except (FileNotFoundError, ValueError):
        return None
    return data if isinstance(data.get('sizes'), dict) else None


def refresh(run, proof=None):
    return write_sizes(run, compute(run, proof))


def refresher(run, stop, interval=REFRESH_SECONDS, log=print):
    """Background thread: refresh the queue cache now and then every `interval` seconds."""
    def loop():
        while True:
            started = time.monotonic()
            try:
                refresh(run)
            except Exception as error:  # a failed refresh keeps the previous cache
                log(f'queue size refresh failed: {type(error).__name__}: {str(error)[:300]}')
            if stop.wait(max(1.0, interval - (time.monotonic() - started))):
                return
    thread = threading.Thread(target=loop, daemon=True, name='queue-sizes')
    thread.start()
    return thread


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run')
    parser.add_argument('--top', type=int, default=0, help='Also list the N largest pending units')
    parser.add_argument('--write', action='store_true', help=f'Write runs/RUN/{SIZES_FILE}')
    args = parser.parse_args()
    run = BASE / 'runs' / args.run
    if not (run / 'store.sqlite').is_file():
        parser.error('Unknown run')
    result = compute(run)
    if args.write:
        write_sizes(run, result)
    print('\n'.join(report_lines(result)))
    if args.top:
        ranked = sorted(result['sizes'].items(), key=lambda item: (-item[1][0], item[0]))[:args.top]
        print(f'largest exclusive pending subtrees (top {args.top}):')
        for uid, (lines, decls) in ranked:
            print(f'  {uid:24s} {lines:>10,} lines  {decls:>8,} decls')


if __name__ == '__main__':
    sys.exit(main())
