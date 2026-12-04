"""Re-score pending and skeleton units on the global paper-size importance scale (V2-T).

    recalibrate.py RUN --dry-run   score with the author model, write runs_recalibrate/table.tsv, no store writes
    recalibrate.py RUN --apply     score any unit not yet scored, then write the store under the dispatch lock
    recalibrate.py RUN --revert    restore every unit's importance_prev

Units with status active or skeleton below level 2 are scored branch by branch (whole subtrees, so the
model compares across levels); U0 and the level-1/2 units are fixed anchors. After scoring, a child is
clamped to its parent's score (child ≤ parent) and level 1 maps to 2 (a unit that already exists).
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sqlite3
import sys
import time

from jsonschema import Draft202012Validator, ValidationError

from claim_sweep import sweep_dispatch
import coverage_progress
import model_client
from pipeline import SAFE_ID, configure
from rebuild import BASE
import store
from watch import append, stamp

ROLE = 'plan_review'  # transport and model of the author: claude-opus-5-5, effort high
PROMPT = 'recalibrate'
TARGET_STATUSES = ('active', 'skeleton')
FIXED_DEPTH = 2  # U0 and levels 1–2 are anchors and keep their scores
MAX_BATCH = 80
LEAF_GRADE = 2
GONE = ('withdrawn', 'merged', 'deduped')
OUT = BASE / 'runs_recalibrate'
LOG = 'recalibrate.jsonl'
SENTENCE_END = re.compile(r'(?<=[.!?。！？])\s+')
DUMPS = ({}, {'ensure_ascii': False}, {'separators': (',', ':')},
         {'separators': (',', ':'), 'ensure_ascii': False})


def dumps_like(original, record):
    """Serialize `record` in the format the stored text used, so a revert is byte-exact."""
    parsed = json.loads(original)
    for options in DUMPS:
        if json.dumps(parsed, **options) == original:
            return json.dumps(record, **options)
    return json.dumps(record)


def locate_run(name):
    if not SAFE_ID.fullmatch(name):
        raise ValueError('Invalid run identifier')
    run = (BASE / 'runs' / name).resolve()
    if not all((run / entry).is_file() for entry in ('manifest.json', 'store.sqlite')):
        raise ValueError(f'Unknown run {name}')
    return run


# ----------------------------------------------------------------- tree

class Tree:
    """All units of one store snapshot, with the decomposition tree read through section nodes."""

    def __init__(self, db, sizes=None):
        self.rows = {}
        for uid, parent, status, text in db.execute('SELECT id,parent,status,record FROM units'):
            record = json.loads(text)
            self.rows[uid] = dict(parent=parent, status=status, text=text, record=record,
                                  section=record.get('kind') == store.SECTION)
        self.parent = {uid: self._real_parent(uid) for uid, row in self.rows.items() if not row['section']}
        self.children = defaultdict(list)
        for uid, parent in self.parent.items():
            if parent is not None:
                self.children[parent].append(uid)
        for items in self.children.values():
            items.sort(key=order_key)
        self.depth = {}
        for uid in sorted(self.parent, key=lambda u: u.count('.')):
            self.depth_of(uid)
        sizes = sizes or {}
        self.exclusive = {uid: (sizes.get(uid) or (0,))[0] for uid in self.parent}

    def _real_parent(self, uid):
        parent = self.rows[uid]['parent']
        while parent is not None and parent in self.rows and self.rows[parent]['section']:
            parent = self.rows[parent]['parent']
        return parent

    def depth_of(self, uid):
        if uid not in self.depth:
            chain, node = [], uid
            while node is not None and node not in self.depth:
                chain.append(node)
                node = self.parent.get(node)
            base = -1 if node is None else self.depth[node]
            for offset, item in enumerate(reversed(chain), 1):
                self.depth[item] = base + offset
        return self.depth[uid]

    def importance(self, uid):
        return self.rows[uid]['record'].get('importance')

    def status(self, uid):
        return self.rows[uid]['status']

    def is_target(self, uid):
        return (uid in self.parent and self.status(uid) in TARGET_STATUSES
                and self.depth[uid] > FIXED_DEPTH)

    def targets(self):
        return sorted((uid for uid in self.parent if self.is_target(uid)), key=order_key)

    def subtree(self, uid):
        result, stack = [], [uid]
        while stack:
            node = stack.pop()
            result.append(node)
            stack.extend(reversed(self.children.get(node, ())))
        return result

    def ancestors(self, uid):
        chain, node = [], self.parent.get(uid)
        while node is not None:
            chain.append(node)
            node = self.parent.get(node)
        return chain[::-1]

    def descendants(self, uid):
        return sum(self.status(node) not in GONE for node in self.subtree(uid)[1:])

    def subtree_pending(self, uid):
        return sum(self.exclusive.get(node, 0) for node in self.subtree(uid))


def order_key(uid):
    return tuple(int(part.removeprefix('i')) for part in uid.split('.')[1:])


def first_sentence(text):
    text = ' '.join((text or '').split())
    return SENTENCE_END.split(text, 1)[0] if text else ''


def short(text, limit=400):
    text = ' '.join((text or '').split())
    return text if len(text) <= limit else text[:limit - 1] + '…'


# ----------------------------------------------------------------- batches

def pack(tree, needed, uid='U0', limit=MAX_BATCH):
    """Whole subtrees, grouping small sibling subtrees; an oversized subtree is split below its root."""
    def inside(node):
        return [item for item in tree.subtree(node) if item in needed]

    found = inside(uid)
    if len(found) <= limit:
        return [found] if found else []
    batches, current = [], [uid] if uid in needed else []
    for child in tree.children.get(uid, ()):
        part = inside(child)
        if not part:
            continue
        if len(part) > limit:
            batches.extend(pack(tree, needed, child, limit))
            continue
        if current and len(current) + len(part) > limit:
            batches.append(current)
            current = []
        current = current + part
    if current:
        batches.append(current)
    return batches


def describe(tree, uid, score=None):
    record = tree.rows[uid]['record']
    item = dict(id=uid, parent=tree.parent[uid], depth=tree.depth[uid], status=tree.status(uid),
                importance=tree.importance(uid), statement=short(record.get('statement')))
    if record.get('parent_role'):
        item['role'] = short(record['parent_role'], 200)
    if idea := first_sentence(record.get('core_idea')):
        item['core_idea'] = short(idea)
    if score is not None:
        item['new_importance'] = score
    return item


def anchors(tree):
    return [dict(id=uid, depth=tree.depth[uid], status=tree.status(uid), importance=tree.importance(uid),
                 statement=short(tree.rows[uid]['record'].get('statement'), 200))
            for uid in sorted(tree.parent, key=order_key)
            if tree.depth[uid] <= FIXED_DEPTH and tree.status(uid) not in GONE]


def payload_for(tree, batch, scores, fixed):
    members = set(batch)
    above = []
    for uid in batch:
        for node in tree.ancestors(uid):
            if node not in members and node not in above:
                above.append(node)
    above.sort(key=lambda node: tree.depth[node])
    units = []
    for uid in batch:
        item = describe(tree, uid)
        item['descendants'] = tree.descendants(uid)
        if tree.status(uid) == 'active':
            item['exclusive_pending_lines'] = tree.exclusive.get(uid, 0)
        item['subtree_pending_lines'] = tree.subtree_pending(uid)
        units.append(item)
    return dict(anchors=fixed,
                ancestors=[describe(tree, node, (scores.get(node) or {}).get('model')) for node in above],
                units=units)


# ----------------------------------------------------------------- model

def validate(validator, answer, ids):
    validator.validate(answer)
    returned = [item['id'] for item in answer['scores']]
    if len(returned) != len(set(returned)) or set(returned) != set(ids):
        missing, extra = sorted(set(ids) - set(returned)), sorted(set(returned) - set(ids))
        raise ValueError(f'scores must list every unit id exactly once; missing {missing[:10]}, extra {extra[:10]}')


def score_batch(run, lang, name, payload, validator):
    ids = [item['id'] for item in payload['units']]
    sandbox = model_client.sandbox_path(run, 'recalibrate', name)
    cost = 0.0

    def telemetry(_command, process):
        nonlocal cost
        for line in process.stdout.splitlines():
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if item.get('type') == 'result' and item.get('total_cost_usd') is not None:
                turn_cost = item['total_cost_usd']
                cost = max(cost, turn_cost)  # a resumed session reports the cumulative cost

    def event(action, message, **fields):
        if action in {'outside_read', 'tool_attempt'}:
            print(f'{name}: {message} ({fields.get("path")})', file=sys.stderr)

    start = time.monotonic()
    session, request = None, payload
    for attempt in range(3):
        try:
            answer, session, _ = model_client.call(
                ROLE, request, session, sandbox, lang, event, f'recalibrate-{time.time_ns()}.log',
                telemetry=telemetry, prompt_role=PROMPT)
        except RuntimeError as error:
            match = re.search(r'output could not be repaired as JSON: .* \(session ([\w-]+)\)$', str(error))
            if attempt == 2 or not match:
                raise
            session = match[1]
            request = {'format_error': 'Return the complete JSON object only.'}
            continue
        try:
            validate(validator, answer, ids)
        except (ValidationError, ValueError) as error:
            if attempt == 2:
                raise
            request = {'format_error': str(error).splitlines()[0][:400],
                       'instruction': 'Return the complete corrected JSON object for every unit.'}
        else:
            return answer, cost, time.monotonic() - start
    raise RuntimeError(f'{name}: no valid answer')


def score(run, tree, cache, *, parallel, lang, out, limit=MAX_BATCH):
    """Score every target without a cached model score; batches whose ancestors are scored elsewhere wait."""
    needed = {uid for uid in tree.targets() if uid not in cache}
    batches = pack(tree, needed, limit=limit)
    if not batches:
        return [], 0.0
    validator = Draft202012Validator(model_client.schema(PROMPT))
    fixed = anchors(tree)
    owner = {uid: index for index, batch in enumerate(batches) for uid in batch}
    waits = [{owner[node] for uid in batch for node in tree.ancestors(uid)
              if node in owner and owner[node] != index} for index, batch in enumerate(batches)]
    stamp_ = time.strftime('%Y%m%d-%H%M%S')
    names = [f'{stamp_}-b{index:02d}-{batch[0]}' for index, batch in enumerate(batches)]
    (out / 'batches').mkdir(parents=True, exist_ok=True)
    finished, results, total = set(), [], 0.0
    print(f'{len(needed)} units in {len(batches)} batches: ' + ', '.join(str(len(batch)) for batch in batches),
          flush=True)
    with ThreadPoolExecutor(parallel) as pool:
        while len(finished) < len(batches):
            ready = [index for index in range(len(batches))
                     if index not in finished and waits[index] <= finished]
            futures = {}
            for index in ready:
                payload = payload_for(tree, batches[index], cache, fixed)
                futures[index] = (payload, pool.submit(score_batch, run, lang, names[index], payload, validator))
            for index, (payload, future) in futures.items():
                answer, cost, elapsed = future.result()
                total += cost
                for item in answer['scores']:
                    cache[item['id']] = dict(model=item['importance'], reason=item['reason'], batch=names[index])
                (out / 'batches' / f'{names[index]}.json').write_text(json.dumps(
                    dict(payload=payload, answer=answer, cost_usd=cost, seconds=round(elapsed, 1)),
                    ensure_ascii=False, indent=1))
                save_cache(out, cache)
                results.append(dict(batch=names[index], units=len(batches[index]), cost_usd=cost,
                                    seconds=round(elapsed, 1)))
                print(f'{names[index]}: {len(batches[index])} units, {elapsed:.0f}s, ${cost:.2f}', flush=True)
                finished.add(index)
    return results, total


def load_cache(out):
    path = out / 'scores.json'
    return json.loads(path.read_text()) if path.is_file() else {}


def save_cache(out, cache):
    path = out / 'scores.json'
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(cache, ensure_ascii=False, indent=0, sort_keys=True))
    temporary.replace(path)


# ----------------------------------------------------------------- resolve / apply / revert

def baseline(tree, uid):
    """The score before any recalibration."""
    record = tree.rows[uid]['record']
    return record['importance_prev'] if 'importance_prev' in record else record.get('importance')


def resolve(tree, cache):
    """New scores for every target with a model score: level 1 → 2, then child ≤ parent, top-down."""
    effective, new = {}, {}
    for uid in sorted(tree.parent, key=lambda node: (tree.depth[node], order_key(node))):
        parent = tree.parent[uid]
        bound = effective.get(parent) if parent is not None else None
        if tree.is_target(uid) and uid in cache:
            value = max(LEAF_GRADE, cache[uid]['model'])
            if bound is not None:
                value = min(value, bound)
            new[uid] = value
            effective[uid] = value
        else:
            effective[uid] = tree.importance(uid)
    return new


def write_table(path, tree, cache, new):
    lines = ['\t'.join(('id', 'depth', 'status', 'old', 'model', 'new', 'clamped', 'descendants',
                        'exclusive_pending_lines', 'statement', 'reason'))]
    for uid in sorted(new, key=order_key):
        model = cache[uid]['model']
        lines.append('\t'.join(map(str, (
            uid, tree.depth[uid], tree.status(uid), baseline(tree, uid), model, new[uid],
            int(new[uid] != max(LEAF_GRADE, model)), tree.descendants(uid), tree.exclusive.get(uid, 0),
            short(tree.rows[uid]['record'].get('statement'), 300).replace('\t', ' '),
            ' '.join(cache[uid]['reason'].split()).replace('\t', ' ')))))
    path.write_text('\n'.join(lines) + '\n')


def summary(tree, new):
    before, after = defaultdict(Counter), defaultdict(Counter)
    for uid, value in new.items():
        before[tree.depth[uid]][baseline(tree, uid)] += 1
        after[tree.depth[uid]][value] += 1
    leaves = Counter(tree.status(uid) for uid, value in new.items() if value <= LEAF_GRADE)
    pending_lines = sum(tree.exclusive.get(uid, 0) for uid, value in new.items()
                        if value <= LEAF_GRADE and tree.status(uid) == 'active')
    # Non-rescored units left above their (rescored) parent.
    above = sum(1 for uid, parent in tree.parent.items()
                if parent in new and uid not in new and tree.status(uid) not in GONE
                and (tree.importance(uid) or 0) > new[parent])
    return dict(units=len(new), changed=sum(baseline(tree, uid) != value for uid, value in new.items()),
                before={depth: dict(sorted(counts.items())) for depth, counts in sorted(before.items())},
                after={depth: dict(sorted(counts.items())) for depth, counts in sorted(after.items())},
                leaves=dict(leaves), leaf_pending_lines=pending_lines, nonrescored_above_parent=above)


def print_summary(data):
    print(f'{data["units"]} units scored, {data["changed"]} change')
    print('depth  before (score:count)                 after')
    for depth in data['before']:
        fmt = lambda counts: ' '.join(f'{k}:{v}' for k, v in counts.items())
        print(f'{depth:>5}  {fmt(data["before"][depth]):36s} {fmt(data["after"][depth])}')
    print(f'≤2: {data["leaves"]}; exclusive pending lines under pending leaves: {data["leaf_pending_lines"]:,}')


def read_tree(run, db=None):
    sizes = (coverage_progress.read_sizes(run) or {}).get('sizes')
    with (store.Store().read() if db is None else nullcontext(db)) as connection:
        if db is None:
            connection.execute('BEGIN')  # one consistent snapshot
        return Tree(connection, sizes)


def apply(run, cache, now=None):
    """Write new scores in one short transaction under the dispatch lock."""
    now = now or stamp()
    repo = store.Store()
    with sweep_dispatch(run), repo.connect() as db:
        tree = read_tree(run, db)
        new = resolve(tree, cache)
        written = 0
        for uid, value in new.items():
            row = tree.rows[uid]
            record = dict(row['record'])
            if 'importance_prev' not in record:
                record['importance_prev'] = record.get('importance')
            record['importance'] = value
            record['importance_recalibrated_at'] = now
            db.execute('UPDATE units SET record=? WHERE id=?', (dumps_like(row['text'], record), uid))
            written += 1
    append(run / LOG, dict(time=now, action='apply', units=written))
    return tree, new


def revert(run):
    repo = store.Store()
    restored = 0
    with sweep_dispatch(run), repo.connect() as db:
        for uid, text in db.execute('SELECT id,record FROM units').fetchall():
            record = json.loads(text)
            if 'importance_prev' not in record:
                continue
            record['importance'] = record.pop('importance_prev')
            record.pop('importance_recalibrated_at', None)
            db.execute('UPDATE units SET record=? WHERE id=?', (dumps_like(text, record), uid))
            restored += 1
    append(run / LOG, dict(time=stamp(), action='revert', units=restored))
    return restored


def execute(run_name, mode, *, parallel=6, out=OUT, rescore=False):
    run = locate_run(run_name)
    configure(run)
    out.mkdir(parents=True, exist_ok=True)
    if mode == 'revert':
        restored = revert(run)
        print(f'Restored importance of {restored} units')
        return dict(restored=restored)
    manifest = json.loads((run / 'manifest.json').read_text())
    cache = {} if rescore else load_cache(out)
    start = time.monotonic()
    tree = read_tree(run)
    calls, cost = score(run, tree, cache, parallel=parallel, lang=manifest.get('lang', 'en'), out=out)
    elapsed = time.monotonic() - start
    if mode == 'apply':
        tree, new = apply(run, cache)
    else:
        new = resolve(tree, cache)
    write_table(out / 'table.tsv', tree, cache, new)
    if mode == 'dry-run':
        write_table(out / 'table_dryrun.tsv', tree, cache, new)
    data = summary(tree, new) | dict(mode=mode, calls=len(calls), cost_usd=round(cost, 4),
                                     model_seconds=round(elapsed, 1))
    with open(out / 'runs.jsonl', 'a') as stream:
        stream.write(json.dumps(dict(time=stamp(), **data, batches=calls), ensure_ascii=False) + '\n')
    print_summary(data)
    print(f'{len(calls)} model calls, ${cost:.2f}, {elapsed:.0f}s')
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('run')
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--dry-run', action='store_const', dest='mode', const='dry-run')
    group.add_argument('--apply', action='store_const', dest='mode', const='apply')
    group.add_argument('--revert', action='store_const', dest='mode', const='revert')
    parser.add_argument('--parallel', type=int, default=6)
    parser.add_argument('--rescore', action='store_true', help='Ignore cached model scores')
    args = parser.parse_args()
    try:
        execute(args.run, args.mode, parallel=args.parallel, rescore=args.rescore)
    except (OSError, sqlite3.Error, ValueError, RuntimeError, ValidationError) as error:
        parser.exit(1, f'{parser.prog}: {error}\n')


if __name__ == '__main__':
    main()
