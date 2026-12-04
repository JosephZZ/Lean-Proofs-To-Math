from collections import defaultdict, deque

CHILD_LIMIT = 15

def child_index(units):
    children = defaultdict(list)
    for unit, (_, _, parent, *_) in units.items():
        children[parent].append(unit)
    return children


def collapse(units, children, protected):
    """Merge qualifying runs into their last unit, preserving all members."""
    compressed = {}
    redirects = {}
    pending = [(unit, None) for unit in children[None]]
    while pending:
        unit, parent = pending.pop()
        total = units[unit][3]
        run = []
        while unit not in protected and len(kids := children.get(unit, ())) == 1:
            child, = kids
            if 100 * units[child][3] < 95 * units[unit][3]:
                break
            run.append(unit)
            unit = child

        exits, members, _, _, own, kind, head = units[unit]
        if run:
            redirects.update((old, unit) for old in run)
            merged = [unit, *reversed(run)]
            exits = tuple(exit_id for old in merged for exit_id in units[old][0])
            members = tuple(member for old in merged for member in units[old][1])
            own = sum(units[old][4] for old in merged)
            head = any(units[old][6] for old in merged)
        compressed[unit] = (exits, members, parent, total, own, kind, head)
        pending.extend((child, unit) for child in children.get(unit, ()))
    return compressed, redirects


def split_evenly(items):
    count = min(CHILD_LIMIT, len(items))
    return [items[i * len(items) // count:(i + 1) * len(items) // count]
            for i in range(count)]


def bucket_children(units):
    """Group by unit kind and immediate child-kind set, then by subtree size."""
    children = child_index(units)
    crowded = deque((unit, kids) for unit, kids in children.items()
                    if unit is not None and len(kids) > CHILD_LIMIT)
    bucket = 0
    while crowded:
        parent, kids = crowded.popleft()
        groups = defaultdict(list)
        for unit in sorted(kids, key=lambda unit: (-units[unit][3], unit)):
            signature = (units[unit][5],
                         tuple(sorted({units[child][5] for child in children.get(unit, ())})))
            groups[signature].append(unit)
        if len(groups) == 1:
            partitions = split_evenly(next(iter(groups.values())))
        else:
            partitions = [[unit for signature in signatures for unit in groups[signature]]
                          for signatures in split_evenly(sorted(groups))]
        for partition in partitions:
            bucket -= 1
            total = sum(units[unit][3] for unit in partition)
            units[bucket] = ((), (), parent, total, 0, 'bucket', False)
            for unit in partition:
                exits, members, _, lines, own, kind, head = units[unit]
                units[unit] = (exits, members, bucket, lines, own, kind, head)
            if len(partition) > CHILD_LIMIT:
                crowded.append((bucket, partition))
    return -bucket


