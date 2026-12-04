import json, collections
C = json.load(open('work/candidates.json'))
todo = collections.OrderedDict(); promote = {}
for c in C:
    t = todo.setdefault(c['unit'], dict(props=[], steps=[]))
    t['steps'].append(c['step'])
    for n in c['names']:
        if n['unit_name']: kind = 'theorem of another unit'
        elif n['global_level'] == 2: kind = 'named proposition'
        elif n['level'] == 1 or c['confirmed']: kind = 'named proposition (promoted from lemma)'; promote.setdefault(n['name'], []).append(c['unit'])
        else: continue   # contested level-0 citation: not a lemma, left to core-idea sharpening
        if n['name'] not in [p['name'] for p in t['props']]: t['props'].append(dict(name=n['name'], statement=n['statement'], kind=kind))
todo = {u: t for u, t in todo.items() if t['props']}
json.dump(todo, open('work/todo_r1.json', 'w'), ensure_ascii=False, indent=1)
json.dump(promote, open('work/promote_r1.json', 'w'), indent=1)
print(len(todo), 'units;', len(promote), 'promoted:', promote)
