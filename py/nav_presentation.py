"""Run-local overlays for human-facing navigation."""
from functools import cache


class Presentation:
    def __init__(self, proof, store, db):
        self.proof, self.store, self.db = proof, store, db
        self.folds = store.nav_folds(db)
        self.bindings = store.binding_markers(db, proof)
        self.doors = {proof.label(node) for node in proof.door_exits} if proof else set()
        self.known_entries = store.known_entries(db) if proof else {}
        self.known_owner = cache(self.known_fold)
        self.notes = cache(lambda name: store.notes(name, db))
        self.chain = cache(self.shell_chain)

    def known_fold(self, name):
        if self.known_entries and name is not None:
            return self.store.known_fold(name, self.db)
        return None

    def known_label(self, owner):
        entry = self.known_entries[owner]
        source = entry['source']
        citation = ' '.join(source['citation'].split())
        theorem = ' '.join(source['theorem_ref'].split())
        return f'Mathlib {theorem}' if source['kind'] == 'mathlib' else f'{citation}, {theorem}'

    def known_wrapper(self, owner):
        entry = self.known_entries[owner]
        name, count = entry['name'], entry['declaration_count']
        return self.with_notes(dict(name=name, unfold=f'known:{name}', count=count, provisional=False,
                                    display=f'known result {self.known_label(owner)}: {count} declarations, folded'))

    def explicit(self, value, *, decorate=True):
        if isinstance(value, list):
            return [self.explicit(item, decorate=decorate) for item in value]
        record = self.visit(value, fold=False) if decorate else value.copy()
        if owner := self.known_owner(record['name']):
            record['annotation'] = f'{record["annotation"]} (inside known result {self.known_label(owner)})'
        return record

    def destination(self, name):
        if name in self.doors or name in self.bindings or self.known_owner(name):
            return None
        return self.folds.get(name, (None, False))[0]

    def provisional(self, names):
        return any(self.folds[name][1] for name in names)

    def shell_chain(self, name):
        shells = []
        seen = set()
        while self.destination(name) == 'shell':
            if name in seen:
                return None
            seen.add(name)
            shells.append(name)
            neighbors = self.proof.neighbors(self.proof.resolve(name))
            if len(neighbors) == 1:
                name = self.proof.label(neighbors[0])
                continue
            successor = None
            for node in neighbors:
                candidate = self.proof.label(node)
                if self.destination(candidate) == 'bookkeeping':
                    continue
                if successor is not None:
                    return None
                successor = candidate
            if successor is None:
                return None
            name = successor
        return (shells, name) if shells else None

    def wrapper(self, shells, target):
        name = shells[0]
        return self.with_notes(dict(name=name, target=target, unfold=name,
                                    display=f'{name} (folded, {len(shells)} layers) → {target}',
                                    provisional=self.provisional(shells)))

    def with_notes(self, record):
        seen = set()
        for field in ('name', 'unit', 'parent', 'id', 'start', 'end', 'meaning_unit', 'target', 'dominator'):
            name = record.get(field)
            if isinstance(name, str) and (marker := self.bindings.get(name)):
                record['binding' if field == 'name' else f'{field}_binding'] = marker
            if isinstance(name, str) and name not in seen:
                seen.add(name)
                if notes := self.notes(name):
                    record['notes' if field == 'name' else f'{field}_notes'] = notes
        file = record.get('file')
        if isinstance(file, str) and file.endswith('.lean'):
            module = file.removesuffix('.lean').replace('/', '.')
            if module not in seen and (notes := self.notes(module)):
                record['file_notes'] = notes
        return record

    def listing(self, items, *, path=False, shown_known=None, explicit_known=False):
        if shown_known is None:
            shown_known = set()
        names = [item.get('name', item.get('id')) if isinstance(item, dict) else None for item in items]
        bookkeeping = [name for name in names if self.destination(name) == 'bookkeeping']
        chains = {}
        hidden = set()
        members = {}
        if path:
            # A path can stop inside a wrapper or follow a side dependency.
            start = 0
            for end, name in enumerate(names):
                if self.destination(name) != 'shell':
                    chain = names[start:end], name
                    if end > start and self.chain(names[start]) == chain:
                        chains[start] = chain
                        hidden.update(range(start + 1, end))
                        if (self.destination(name) != 'bookkeeping' and name not in self.doors
                                and not self.known_owner(name)):
                            hidden.add(end)
                    start = end + 1
        else:
            for index, name in enumerate(names):
                if (chain := self.chain(name)) is not None:
                    chains[index] = chain
                    for shell in chain[0][1:]:
                        members.setdefault(shell, name)
            hidden = {index for index, name in enumerate(names) if name in members}

        output = []
        for index, (name, item) in enumerate(zip(names, items)):
            if index in hidden:
                continue
            owner = self.known_owner(name)
            # A module row may contain exits outside the declaration's dominator subtree.
            if owner and isinstance(item, dict) and 'exits' not in item:
                if explicit_known:
                    output.append(self.explicit(item))
                elif owner not in shown_known:
                    output.append(self.known_wrapper(owner))
                    shown_known.add(owner)
            elif self.destination(name) == 'bookkeeping':
                if bookkeeping:
                    key = self.store.bookkeeping_list(bookkeeping, self.db)
                    output.append(dict(display=f'bookkeeping: {len(bookkeeping)} items (unfold {key})',
                                       unfold=key, count=len(bookkeeping),
                                       provisional=self.provisional(bookkeeping)))
                    bookkeeping = []
            elif index in chains:
                output.append(self.wrapper(*chains[index]))
            else:
                if isinstance(item, dict) and item.get('dominator') in members:
                    head = members[item['dominator']]
                    while head in members:
                        head = members[head]
                    item = item | {'dominator': f'folded shell (unfold {head})'}
                output.append(self.visit(item, shown_known=shown_known))
        return output

    def visit(self, value, *, fold=True, shown_known=None):
        if fold and shown_known is None:
            shown_known = set()
        if isinstance(value, dict):
            output = {key: self.listing(item, path=key == 'path', shown_known=shown_known)
                      if fold and isinstance(item, list) else self.visit(item, fold=fold, shown_known=shown_known)
                      for key, item in value.items()}
            return self.with_notes(output)
        if isinstance(value, list):
            if fold:
                return self.listing(value, shown_known=shown_known)
            return [self.visit(item, fold=False) for item in value]
        return value

    def unfold(self, key):
        if key.startswith('known:'):
            name = key.removeprefix('known:')
            owner = next((uid for uid, entry in self.known_entries.items() if entry['name'] == name), None)
            if owner is None:
                raise ValueError(f'No cited fold for {name}')
            items = [dict(name=member) for member, in self.db.execute(
                'SELECT name FROM known_folds WHERE unit=? ORDER BY name', (owner,))]
            return self.known_wrapper(owner) | dict(items=self.visit(items, fold=False))
        if key.startswith('bookkeeping:'):
            names = self.store.unfold_bookkeeping(key, self.db)
            items = [dict(name=name, provisional=self.folds[name][1])
                     if self.destination(name) == 'bookkeeping' else dict(name=name) for name in names]
            return dict(items=self.visit(items, fold=False))
        name = self.proof.label(self.proof.resolve(key))
        chain = self.chain(name)
        if chain is None:
            raise ValueError(f'No folded shell chain for {name}')
        shells, target = chain
        return self.with_notes(dict(name=name, target=target,
                                    layers=self.visit([dict(name=shell, provisional=self.folds[shell][1])
                                                       for shell in shells], fold=False)))
