#!/usr/bin/env python3
"""Navigate the reproducible map and attach current meaning-unit annotations."""
import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
from functools import cached_property
from pathlib import Path
import json
import mmap
import os
import re
import sqlite3
import sys
from time import monotonic

from lean_syntax import IDENT, argument_tokens, balanced_groups, body_start, mask, top_matches
from model_client import LIMITED_NAV, WEB_SEARCH_ROLES
from nav_presentation import Presentation
from rebuild import INDEX
from source import Source, mathlib_check
from store import NAV_PRESENTATION_ROLES, Store

INDEX = Path(os.environ.get("RH_V2_RUN_MAP", INDEX))
NAME = re.compile(IDENT)
THEOREMS = {"thm", "theorem", "lemma"}
DEFINITIONS = {"def", "abbrev", "opaque", "ind", "instance", "structure", "class", "inductive"}

def compact(value, limit=200):
    value = ' '.join((value or '').split())
    return value if len(value) <= limit else value[:limit - 1] + '…'


def resolve_declaration(db, name):
    row = db.execute('SELECT id,name FROM decl WHERE name=?', (name,)).fetchone()
    if row:
        return row
    rows = db.execute('SELECT id,name FROM decl WHERE short=? LIMIT 4', (name,)).fetchall()
    if not rows:
        raise ValueError(f'Unknown declaration {name}')
    if len(rows) != 1:
        raise ValueError(f'Ambiguous declaration {name}: ' + ', '.join(row[1] for row in rows))
    return rows[0]


class Map:
    def __init__(self, db, graph, *, allow_lean=True, schema='main'):
        self.db = db
        self.allow_lean = allow_lean
        self.schema = schema
        words = memoryview(graph).cast('I')
        size, edges = words[:2]
        cut = 3 + size
        self.offsets = (words[2:cut], words[cut + edges:cut + edges + size + 1])
        reverse_start = cut + edges + size + 1
        end = reverse_start + edges
        self.edges = (words[cut:cut + edges], words[reverse_start:end])
        self.exit_flags = memoryview(graph)[4 * end:4 * end + size]
        if len(self.exit_flags) != size:
            raise ValueError('The index lacks unit exit flags; rebuild it offline')

    def query(self, sql, *params):
        return self.db.execute(sql, params)

    def neighbors(self, node, reverse=False):
        offsets, edges = self.offsets[reverse], self.edges[reverse]
        return edges[offsets[node]:offsets[node + 1]]

    def label(self, node):
        if node is None:
            return None
        if node < 0:
            return f'bucket:{-node}'
        return self.query('SELECT name FROM decl WHERE id=?', node).fetchone()[0]

    def resolve(self, name):
        return resolve_declaration(self.db, name)[0]

    def owner(self, node):
        row = self.query('SELECT unit FROM membership WHERE id=?', node).fetchone()
        return row[0] if row else None

    def has_pin_log(self):
        return self.query(f"SELECT 1 FROM {self.schema}.sqlite_master WHERE name='pin_log'").fetchone() is not None

    @cached_property
    def door_exits(self):
        if not self.has_pin_log():
            return {}
        return {node: (unit, role) for node, unit, role in self.query("""
            SELECT node,caller_unit,role FROM pin_log
            JOIN forced_exit ON forced_exit.id=pin_log.node AND forced_exit.time=pin_log.time
            WHERE kind='door' AND action='pin'
        """)}

    def exit_reference(self, node):
        name = self.label(node)
        if node in self.door_exits:
            return dict(name=name, exit_kind='door', display=f'{name} [door]')
        return dict(name=name)

    def details(self, node):
        row = self.query('''
          SELECT decl.name,decl.kind,sources.signature,unit FROM decl LEFT JOIN sources USING(id)
          LEFT JOIN membership USING(id) WHERE id=?
        ''', node).fetchone()
        data = dict(name=row[0], kind=row[1], statement=compact(row[2]), unit=self.label(row[3]))
        return data

    def full_source(self, node):
        name, file, line = self.query(
            'SELECT d.name,s.file,s.line FROM decl d JOIN sources s USING(id) WHERE id=?',
            node).fetchone()
        if not file:
            raise ValueError(f'No source file for {name}')
        source = Source(name, file, line)
        return source.text, source

    def statements(self, names):
        output = []
        missing = []
        for spelling in names:
            try:
                node = self.resolve(spelling)
            except ValueError as error:
                if not str(error).startswith('Unknown declaration'):
                    raise
                record = dict(name=spelling, kind=None, text=None, file=None, line=None)
                output.append(record)
                missing.append(record)
                continue
            name, kind, signature, file, line = self.query(
                'SELECT d.name,d.kind,s.signature,s.file,s.line FROM decl d JOIN sources s USING(id) WHERE id=?',
                node).fetchone()
            record = dict(name=name, kind=kind, text=signature, file=file, line=line)
            output.append(record)
            try:
                _, source = self.full_source(node)
            except ValueError:
                if signature is None:
                    missing.append(record)
            else:
                text = signature if kind in THEOREMS and not source.separator else source.signature
                record.update(text=text, line=source.span[0] + 1,
                              end_line=source.span[2] + 1)
        signatures = mathlib_check([record['name'] for record in missing]) if self.allow_lean else {}
        for record in missing:
            record['text'] = signatures.get(record['name'])
        return output

    def source_record(self, name, kinds):
        node = self.resolve(name)
        name, kind = self.query('SELECT name,kind FROM decl WHERE id=?', node).fetchone()
        if kind not in kinds:
            raise ValueError(f'{name} has declaration kind {kind}')
        text, source = self.full_source(node)
        return dict(name=name, kind=kind, text=text, file=source.file,
                    line=source.span[0] + 1, end_line=source.span[2] + 1)

    def direct(self, node):
        records = []
        ids = self.neighbors(node)
        for start in range(0, len(ids), 800):
            batch = tuple(ids[start:start + 800])
            rows = self.query(f"""
                SELECT d.name,d.kind,m.unit,d.project FROM decl d LEFT JOIN membership m USING(id)
                WHERE d.id IN ({','.join('?' for _ in batch)}) ORDER BY d.id
            """, *batch)
            records.extend(dict(name=name, kind=kind, unit=self.label(unit),
                                origin='project' if project else 'mathlib')
                           for name, kind, unit, project in rows)
        return records

    def unit_summary(self, row, statements=False):
        node, total, own, kind, exits = row
        entries = [self.exit_reference(node) for node in json.loads(exits)]
        if statements:
            for entry, statement in zip(entries, self.statements([entry['name'] for entry in entries])):
                entry['statement'] = statement['text']
        return dict(id=self.label(node), lines=total, own_lines=own, kind=kind,
                    multi_exit=len(entries) > 1, exits=entries)

    def unit(self, name):
        member = None
        if re.fullmatch(r'bucket:[1-9][0-9]{0,17}', name):
            node = -int(name.partition(':')[2])
        else:
            member = self.resolve(name)
            node = member if self.query("SELECT 1 FROM unit WHERE id=?", member).fetchone() else self.owner(member)
            if node is None:
                raise ValueError(f'{self.label(member)} has no proof-map unit')
        row = self.query('SELECT parent,lines,own,kind,exits FROM unit WHERE id=?', node).fetchone()
        if row is None:
            raise ValueError(f'Unknown unit {name}')
        parent, total, own, kind, exits = row
        data = self.unit_summary((node, total, own, kind, exits), statements=True)
        if member is not None and member != node:
            data['name'] = self.label(member)
        data['parent'] = self.label(parent)
        data['children'] = self.unit_children(node, total)
        count, lines = self.query(
            'SELECT count(*),coalesce(sum(lines),0) FROM unit WHERE parent=?', node).fetchone()
        data['more'] = dict(count=count - len(data['children']),
                            lines=lines - sum(child['lines'] for child in data['children']))
        return data

    def unit_children(self, node, total, level=0):
        rows = self.query(
            'SELECT id,lines,own,kind,exits FROM unit WHERE parent=? ORDER BY lines DESC,id LIMIT ?',
            node, 15 if level == 0 else 8)
        children = []
        for row in rows:
            child = self.unit_summary(row)
            if total > 0 and 100 * child['lines'] >= 60 * total:
                child['wrapper'] = True
                if level < 3:
                    child['children'] = self.unit_children(row[0], child['lines'], level + 1)
            children.append(child)
        return children

    def find(self, substring):
        ids = self.query('''
            SELECT id FROM decl WHERE instr(lower(name),lower(?)) > 0
            ORDER BY (name=? OR short=?) DESC, project DESC, length(name), name LIMIT 20
        ''', substring, substring, substring)
        matches = [node for node, in ids]
        return [self.details(node) for node in matches[:20]]

    def neighborhood(self, name, reverse):
        node = self.resolve(name)
        ids = self.neighbors(node, reverse)
        grouped = defaultdict(list)
        counts = Counter()
        # SQL batches avoid one lookup per edge at high-degree library declarations.
        for start in range(0, len(ids), 800):
            batch = tuple(ids[start:start + 800])
            rows = self.query(f'''
                SELECT id,unit,project FROM decl LEFT JOIN membership USING(id)
                WHERE id IN ({','.join('?' for _ in batch)})
            ''', *batch)
            for other, unit, project in rows:
                counts[unit] += 1
                if len(grouped[unit]) < 8 or project:
                    grouped[unit].append((not project, other))
        owner = self.owner(node)
        units = sorted(grouped, key=lambda u: (u != owner, u is None, -counts[u], u or 0))
        groups = []
        for unit in units[:28]:
            other = sorted(grouped[unit])[:8]
            groups.append(dict(unit=self.label(unit), names=[dict(name=self.label(i)) for _, i in other],
                               more=counts[unit] - len(other)))
        return dict(name=self.label(node), total=len(ids), groups=groups,
                    omitted_groups=max(0, len(units) - 28))

    def path(self, a, b):
        start, end = self.resolve(a), self.resolve(b)
        flags = self.exit_flags
        overrides = self.query('SELECT id,flag FROM exit_override').fetchall()
        if overrides:
            flags = bytearray(flags)
            for node, flag in overrides:
                flags[node] = flag
        # Scores break ties among shortest paths by the number of unit exits.
        front, back = {start: (None, flags[start])}, {end: (None, flags[end])}
        left, right = [start], [end]
        meeting = start if start == end else None
        while left and right and meeting is None:
            reverse = len(left) > len(right)
            own, other = (back, front) if reverse else (front, back)
            layer = right if reverse else left
            upcoming = {}
            for node in layer:
                score = own[node][1]
                for neighbor in self.neighbors(node, reverse):
                    if neighbor not in own:
                        previous = upcoming.get(neighbor)
                        if previous is None or score > previous[1] - flags[neighbor]:
                            upcoming[neighbor] = (node, score + flags[neighbor])
            crossing = [node for node in upcoming if node in other]
            if crossing:
                meeting = max(crossing, key=lambda node: (
                    upcoming[node][1] + other[node][1] - flags[node], -node
                ))
            own.update(upcoming)
            if reverse:
                right = upcoming
            else:
                left = upcoming
        steps = []
        if meeting is not None:
            node = meeting
            while node is not None:
                steps.append(node)
                node = front[node][0]
            steps.reverse()
            node = back[meeting][0]
            while node is not None:
                steps.append(node)
                node = back[node][0]
        return dict(start=self.label(start), end=self.label(end), hops=len(steps) - 1 if steps else None,
                    path=[dict(**self.exit_reference(node), unit=self.label(self.owner(node)),
                               exit=bool(flags[node])) for node in steps])

    def providers(self, name):
        node = self.resolve(name)
        label = self.label(node)
        names = {label, label.rsplit('.', 1)[-1]}
        users = self.neighbors(node, True)
        found = []
        deadline = monotonic() + 2.2
        scan_limited = False
        for start in range(0, len(users), 500):
            if monotonic() >= deadline:
                return dict(name=label, applications=found, limited=True, scan_limited=True)
            batch = tuple(users[start:start + 500])
            for user, in self.query(f"""
                SELECT d.id FROM decl d JOIN sources s USING(id)
                WHERE d.kind='thm' AND d.id IN ({','.join('?' for _ in batch)}) AND s.signature IS NOT NULL
            """, *batch):
                if monotonic() >= deadline:
                    return dict(name=label, applications=found, limited=True, scan_limited=True)
                try:
                    source = self.full_source(user)[0]
                except ValueError:
                    continue
                # In an extremely long declaration only scan the first portion.
                scan_limited |= len(source) > 160_000
                for args in applications(source[:160_000], names):
                    premises = []
                    dependencies = None
                    for arg in args[:40]:
                        expression = re.sub(r'^\s*fun\b.*?=>', '', arg, count=1, flags=re.S)
                        match = NAME.search(expression)
                        if match is None:
                            premises.append(dict(argument=compact(arg, 100), statement=''))
                            continue
                        spelling = match[0].removeprefix('_root_.')
                        if dependencies is None:
                            dependencies = defaultdict(list)
                            adjacent = self.neighbors(user)
                            for pos in range(0, len(adjacent), 500):
                                batch = tuple(adjacent[pos:pos + 500])
                                for dep, name in self.query(
                                    f"SELECT id,name FROM decl WHERE id IN ({','.join('?' for _ in batch)})",
                                    *batch,
                                ):
                                    dependencies[name.rsplit('.', 1)[-1]].append((name, dep))
                        choices = [(n, i) for n, i in dependencies[spelling.rsplit('.', 1)[-1]]
                                   if n == spelling or n.endswith('.' + spelling)]
                        detail = self.details(choices[0][1]) if len(choices) == 1 else {}
                        statement = detail.get('statement') or (local_type(source, spelling) if '.' not in spelling else '')
                        premises.append(dict(argument=compact(arg, 100), statement=statement,
                                             **({'name': detail['name']} if detail else {})))
                    found.append(dict(**self.details(user), arguments=premises, more_arguments=max(0, len(args) - 40)))
                    break
                if len(found) >= 12:
                    return dict(name=label, applications=found, limited=True, scan_limited=scan_limited)
        return dict(name=label, applications=found, limited=scan_limited, scan_limited=scan_limited)


def applications(source, names):
    start = body_start(source)
    if not start:
        return
    code = mask(source)
    for match in NAME.finditer(code, start.end()):
        spelling = match[0].removeprefix('_root_.')
        if spelling not in names and not any(name.endswith('.' + spelling) for name in names):
            continue
        if '.' not in spelling and local_type(source, spelling):
            continue
        args = [source[a:b] for a, b in argument_tokens(code, match.end())]
        line = code[code.rfind('\n', 0, match.start()) + 1: match.start()]
        if args or re.search(r'\b(?:apply|eapply|exact|refine|return)\s+@?\s*$', line):
            yield args


def local_type(source, name):
    name = name.split('.', 1)[0]
    code = mask(source)
    start = body_start(source)
    header_end = start.start() if start else len(source)
    for opener in ('(', '{', '[', '⦃'):
        for begin, end, group in balanced_groups(code[:header_end], opener):
            separator = next(top_matches(group, ':'), None)
            if separator and name in group[:separator.start()].split():
                return compact(source[begin + 1 + separator.end():end])
    match = re.search(r'(?m)^\s*(?:have|let)\s+' + re.escape(name) +
                      r'\s*:\s*([^\n]+?)(?:\s*:=|$)', code)
    return compact(source[match.start(1):match.end(1)]) if match else ''


@contextmanager
def open_map(*, allow_lean=None, index=None):
    if allow_lean is None:
        allow_lean = os.environ.get('RH_V2_STAGE') != 'skeleton'
    if index is None:
        index = INDEX
    with (index / 'uses.bin').open('rb') as stream, mmap.mmap(
            stream.fileno(), 0, access=mmap.ACCESS_READ) as graph:
        db = sqlite3.connect((index / 'index.sqlite').as_uri() + '?mode=ro', uri=True)
        proof = Map(db, graph, allow_lean=allow_lean)
        stat = os.fstat(stream.fileno())
        proof.graph_key = f'{stat.st_dev}-{stat.st_ino}-{stat.st_size}-{stat.st_mtime_ns}'
        try:
            yield proof
        finally:
            close_map(proof)
            db.close()


def close_map(proof):
    for view in (*proof.offsets, *proof.edges, proof.exit_flags):
        view.release()


def annotate(data, store, db):
    """Attach text to every structured declaration reference in a result."""
    cache = {}

    def lookup(name):
        if name not in cache:
            cache[name] = store.annotate(name, db)
        return cache[name]

    def visit(value):
        if isinstance(value, list):
            return [visit(item) for item in value]
        if not isinstance(value, dict):
            return value
        output = {key: visit(item) for key, item in value.items()}
        if 'name' in value:
            output.update(lookup(value['name']))
        for key in ('unit', 'parent', 'id', 'start', 'end'):
            name = value.get(key)
            if isinstance(name, str) and not name.startswith('bucket:') and not re.fullmatch(r'U0(?:\.i?\d+)*', name):
                output[f'{key}_annotation'] = lookup(name)['annotation']
        return output

    return visit(data)


def note_target(proof, name, db):
    if re.fullmatch(r'U0(?:\.i?[1-9][0-9]*)*', name):
        if db.execute('SELECT 1 FROM units WHERE id=?', (name,)).fetchone():
            return name
    if re.fullmatch(r'bucket:[1-9][0-9]{0,17}', name):
        if proof.query('SELECT 1 FROM unit WHERE id=?', -int(name.partition(':')[2])).fetchone():
            return name
    try:
        return proof.label(proof.resolve(name))
    except ValueError as error:
        file = name.replace('.', '/') + '.lean'
        if str(error).startswith('Unknown declaration') and proof.query(
                'SELECT 1 FROM decl WHERE file=? LIMIT 1', file).fetchone():
            return name
        raise


def present_navigation(action, data, proof, store, db, *, presentation=None):
    if presentation is None:
        presentation = Presentation(proof, store, db)
    if action == 'stmt':
        if isinstance(data, dict):
            return presentation.listing([data], explicit_known=True)[0]
        return presentation.listing(data, explicit_known=True)
    if action in {'proof', 'def'}:
        return presentation.explicit(data)
    return presentation.visit(data, fold=action != 'lib')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('unit', 'find', 'stmt', 'def', 'proof', 'uses', 'usedby', 'path', 'providers', 'lib',
                 'note', 'unfold', 'door'):
        command = commands.add_parser(name)
        command.add_argument('names', nargs=2 if name == 'note' else
                             '+' if name in ('stmt', 'proof', 'path') else 1)
        command.add_argument('--role', choices=sorted(NAV_PRESENTATION_ROLES | LIMITED_NAV.keys()),
                             required=name == 'proof')
        if name == 'proof':
            command.add_argument('--forbid', action='append', default=[])
            command.add_argument('--json', action='store_true', help='Include source location and annotation')
    args = parser.parse_args()
    action = args.command
    name = args.names[0]
    store = Store()
    human = args.role in NAV_PRESENTATION_ROLES
    try:
        if args.role in LIMITED_NAV and action not in LIMITED_NAV[args.role]:
            raise ValueError(f'REFUSED: {args.role} cannot use {action}')
        if action in {'note', 'unfold', 'door'} and not human:
            raise ValueError(f'REFUSED: {action} requires splitter, plan_review or editor')
        if action == 'door':
            import pin

            unit = os.environ.get('RH_V2_NAV_UNIT')
            if not unit or not all(os.environ.get(key) for key in
                                   ('RH_V2_NAV_RUN', 'RH_V2_RUN_MAP', 'RH_V2_RUN_STORE')):
                raise ValueError('door requires a run and unit context')
            state_path = os.environ.get('RH_V2_NAV_STATE')
            state = json.loads(Path(state_path).read_text()) if state_path else {}
            plan = state.get('plan') or {}
            if state.get('stage') == 'lean_editor':
                confirmed = state['confirmed']
                plan = confirmed['plan']
                plan = plan | {'library': plan['library'] + confirmed['editor']['library']}
            proposal = pin.propose_door(name, args.role, unit, os.environ.get('RH_V2_NAV_REQUEST'), plan)
            data = dict(accepted=proposal['status'] in {'pending', 'applied'}, proposal=proposal)
        elif action == 'lib':
            with store.connect() as db:
                history = store.history(name, db)
                cited = store.cited_entry(name, db)
                if not history and cited is None:
                    raise ValueError(f'Unknown library entry: {name}')
                data = dict(name=name, current=history[-1] if history else cited, history=history)
                if cited is not None:
                    data['cited_result'] = cited
                data = annotate(data, store, db)
                if human:
                    data = present_navigation(action, data, None, store, db)
        else:
            with open_map(allow_lean=False if args.role in WEB_SEARCH_ROLES else None) as proof:
                if action == 'note':
                    run = os.environ.get('RH_V2_NAV_RUN')
                    unit = os.environ.get('RH_V2_NAV_UNIT')
                    if not run or not unit:
                        raise ValueError('note requires a run and unit context')
                    with store.connect() as db:
                        target = note_target(proof, name, db)
                        data = dict(note=store.add_note(target, args.names[1], args.role, unit, run,
                                                        os.environ.get('RH_V2_NAV_REQUEST'), db))
                elif action == 'unfold':
                    with store.connect() as db:
                        data = Presentation(proof, store, db).unfold(name)
                        data = annotate(data, store, db)
                elif action == 'proof':
                    if len(args.names) != 1:
                        raise ValueError('proof requires one declaration')
                    data = proof.source_record(name, THEOREMS)
                elif action == 'def':
                    data = proof.source_record(name, DEFINITIONS)
                elif action == 'stmt':
                    data = proof.statements(args.names)
                    if len(args.names) == 1:
                        data = data[0]
                    if any(record['text'] is None for record in (data if isinstance(data, list) else [data])):
                        raise ValueError('No statement available for one or more declarations')
                elif action in ('uses', 'usedby'):
                    data = proof.neighborhood(name, action == 'usedby')
                elif action == 'path':
                    if len(args.names) != 2:
                        raise ValueError('path requires two declarations')
                    data = proof.path(*args.names)
                else:
                    data = getattr(proof, action)(name)
                if action not in {'note', 'unfold'}:
                    with store.connect() as db:
                        data = annotate(data, store, db)
                        if human:
                            data = present_navigation(action, data, proof, store, db)
                        elif args.role is None and action in {'stmt', 'def'}:
                            data = Presentation(proof, store, db).explicit(data, decorate=False)
        if action == 'proof' and not args.json:
            print(' '.join(filter(None, (data['annotation'], data.get('binding')))), file=sys.stderr)
            for note in data.get('notes', ()):
                print(note, file=sys.stderr)
            sys.stdout.buffer.write(data['text'].encode())
        else:
            print(json.dumps(data, ensure_ascii=False, indent=2))
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
