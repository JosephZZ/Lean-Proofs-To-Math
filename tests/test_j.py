"""Fixture-based acceptance tests for unit bindings and coverage advice."""
import json
from argparse import Namespace
from array import array
from pathlib import Path
import sqlite3
import tempfile
from unittest import TestCase, main
from unittest.mock import patch

import coverage
import model_client
import nav
from obs import observation
import pipeline
from rebuild import BASE, INITIAL
import store
from test_b import split


ESTABLISHED = '[unit U0.1 established]'
DRAFT = '[draft child of U0.2, in progress]'
ROOT = 'riemannHypothesis'


def setup_map(index, extra=0):
    index.mkdir()
    premises = [f'F.p{i}' for i in range(14)]
    direct = ['F.established', 'F.draft', 'F.near', 'F.unrelated', 'F.same', 'F.subset']
    extra_names = [f'F.extra{i}' for i in range(extra)]
    graph = {
        ROOT: direct,
        'F.established': [*premises[:9], 'Mathlib.a'],
        'F.draft': [*premises[:9], 'Mathlib.c'],
        'F.near': [*premises[:10], 'Mathlib.b'],
        'F.unrelated': [premises[12]],
        'F.same': [premises[11]],
        'F.subset': [premises[10]],
        'F.owner': ['F.draft', 'F.established'],
    } | dict.fromkeys(extra_names, [premises[13]])
    names = [*graph, *premises, 'Mathlib.a', 'Mathlib.b', 'Mathlib.c']
    ids = {name: node for node, name in enumerate(names)}
    with sqlite3.connect(index / 'index.sqlite') as db, sqlite3.connect(
            (INITIAL / 'index.sqlite').as_uri() + '?mode=ro', uri=True) as template:
        for sql, in template.execute("SELECT sql FROM sqlite_master WHERE type='table'"):
            db.execute(sql)
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='exit_override'").fetchone():
            db.execute('CREATE TABLE exit_override(id INTEGER PRIMARY KEY, flag INTEGER)')
        for name, node in ids.items():
            db.execute('INSERT INTO decl VALUES (?,?,?,?,?,?,?)', (
                node, name, name.rsplit('.', 1)[-1], 'thm', int(not name.startswith('Mathlib.')), None, None))
            statement = {'F.established': 'SameProp', 'F.same': '\n  SameProp'}.get(name, f'Prop{node}')
            db.execute('INSERT INTO sources VALUES (?,?,?,?,?,?)',
                       (node, f'theorem {name} : {statement}', '', 'thm', None, None))
            db.execute('INSERT INTO membership VALUES (?,0)', (node,))
            db.execute('INSERT INTO dom VALUES (?,NULL,0,1,1,1,0)', (node,))
        db.execute("INSERT INTO unit VALUES (0,NULL,?,1,'unit','[0,1,2]')", (len(names),))
    forward = [[ids[dep] for dep in graph.get(name, ())] for name in names]
    reverse = [[] for _ in names]
    for node, deps in enumerate(forward):
        for dep in deps:
            reverse[dep].append(node)
    packed = array('I', [len(names), sum(map(len, forward))])
    for adjacency in (forward, reverse):
        offset = 0
        packed.append(offset)
        for deps in adjacency:
            offset += len(deps)
            packed.append(offset)
        packed.extend(dep for deps in adjacency for dep in deps)
    (index / 'uses.bin').write_bytes(packed.tobytes() + bytes(len(names) + (-len(names) % 4)))


class UnitBinding(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=BASE / 'tests')
        self.addCleanup(temp.cleanup)
        self.run_dir = Path(temp.name)
        self.index = self.run_dir / 'map'
        self.enterContext(patch.object(nav, 'INDEX', self.index))
        self.enterContext(patch.object(store, 'DB', self.run_dir / 'store.sqlite'))
        self.enterContext(patch.object(model_client, 'call', side_effect=AssertionError('live model call')))
        self.env = {'RH_V2_RUN_MAP': str(self.index), 'RH_V2_RUN_STORE': str(store.DB),
                    'RH_V2_STAGE': 'skeleton'}
        repo = store.Store()
        with repo.connect() as db:
            repo._insert_unit(db, 'U0.1', ['F.established'], 'skeleton',
                              dict(statement='Established statement.'))
            repo._insert_unit(db, 'U0.1.1', ['F.p10'], 'passed', {})
            repo._insert_unit(db, 'U0.2', ['F.owner'], 'active', {})
        repo.write('theorems', 'F.draft', 'U0.2', 'Draft statement.')
        self.draft_state = self.run_dir / 'units/U0.2/state.json'
        self.draft_state.parent.mkdir(parents=True)
        pipeline.save(self.draft_state, dict(stage='prover', plan=split(children=[dict(name='draft')])))

    def navigate(self, role, *args):
        output = model_client.navigate(role, list(args), self.env)['output']
        self.assertTrue(output.startswith(('{', '[')), output)
        return json.loads(output)

    def test_binding_views_refresh(self):
        setup_map(self.index)
        uses = self.navigate('splitter', 'uses', ROOT)
        records = {item['name']: item for group in uses['groups'] for item in group['names']}
        self.assertEqual(records['F.established']['binding'], ESTABLISHED)
        self.assertEqual(records['F.established']['annotation'], 'Established statement.')
        self.assertEqual(records['F.draft']['binding'], DRAFT)
        self.assertEqual(records['F.draft']['annotation'], 'Draft statement.')
        for name, marker in [('F.established', ESTABLISHED), ('F.draft', DRAFT)]:
            self.assertEqual(self.navigate('editor', 'find', name)[0]['binding'], marker)
            self.assertEqual(self.navigate('plan_review', 'stmt', name)['binding'], marker)
            unit = self.navigate('plan_review', 'unit', name)
            self.assertEqual(unit['binding'], marker)
            self.assertEqual(next(item['binding'] for item in unit['exits'] if item['name'] == name), marker)
            self.assertEqual(self.navigate('editor', 'path', ROOT, name)['end_binding'], marker)
            self.assertEqual(self.navigate('splitter', 'usedby', name)['binding'], marker)
        for action, name in [('uses', ROOT), ('find', 'F.established'), ('stmt', 'F.draft')]:
            self.assertNotIn('binding', json.dumps(self.navigate('lean_prover', action, name)))

        with nav.open_map() as proof, store.Store().connect() as db:
            source = 'theorem F.owner : Prop := by\n  exact F.draft F.established'
            with patch.object(proof, 'full_source', return_value=(source, None)):
                providers = nav.present_navigation('providers', proof.providers('F.draft'), proof, store.Store(), db)
            self.assertEqual(providers['binding'], DRAFT)
            self.assertEqual(providers['applications'][0]['arguments'][0]['binding'], ESTABLISHED)

        with patch.object(nav.Map, 'full_source') as full_source:
            signature = f'theorem {ROOT} : Root'
            full_source.return_value = (signature, Namespace(text=signature, signature=signature,
                signature_names=lambda: [], separator=None, span=(0, 0, 0, 0)))
            unit = pipeline.Unit(self.run_dir, 'U0', Namespace(), self.env, None)
            unit.step()
            rows = unit.observed()['rows']
            for key in ('5', '6', '10'):
                self.assertIn(ESTABLISHED, json.dumps(rows[key]))
                self.assertIn(DRAFT, json.dumps(rows[key]))
            self.assertIn('[unit U0 established]', json.dumps(rows['7']))
            raw = observation('U0', allow_lean=False, role='lean_prover')
            self.assertNotIn(DRAFT, json.dumps(raw))
            self.assertNotIn(ESTABLISHED, json.dumps(raw))
            for stage in ('paused', 'done'):
                pipeline.save(self.draft_state, dict(stage=stage, plan=split(children=[dict(name='draft')])))
                self.assertNotIn(DRAFT, json.dumps(unit.observed()))
                self.assertNotIn(DRAFT, json.dumps(self.navigate('editor', 'find', 'F.draft')))
            pipeline.save(self.draft_state, dict(stage='coverage', candidate=split(children=[dict(name='draft')])))
            self.assertEqual(self.navigate('editor', 'find', 'F.draft')[0]['binding'], DRAFT)
            with store.Store().connect() as db:
                store.Store()._insert_unit(db, 'U0.3', ['F.draft'], 'active', {})
            self.assertEqual(self.navigate('editor', 'find', 'F.draft')[0]['binding'], '[unit U0.3 established]')

    def test_coverage_notes_reach_splitter_and_reviewer(self):
        setup_map(self.index)
        children = [dict(name=f'F.{name}', statement=name, precise_statement=name,
                         importance=2, role='helper') for name in ('near', 'unrelated', 'same', 'subset')]
        proposal = split(
            children=children, existing=[dict(name='F.established', role='helper')],
            rows=[*(dict(name=item['name'], destination='child_unit', target=item['name']) for item in children),
                  dict(name='F.draft', destination='theorem_library'),
                  dict(name='F.established', destination='existing_unit', target='F.established')])
        unit = pipeline.Unit(self.run_dir, 'U0', Namespace(), self.env, None)
        unit.state['sessions'] = {'editor': 'fixture-reviewer', 'splitter': 'fixture-splitter'}
        incomplete = proposal | {'rows': [row for row in proposal['rows'] if row['name'] != 'F.unrelated']}
        unit.checkpoint('coverage', candidate=incomplete)
        unit.step()
        self.assertEqual(unit.state['stage'], 'split')
        failure = pipeline.read(unit.directory / 'coverage-0.json')
        self.assertIn('Missing dependency: F.unrelated', failure['errors'])
        with patch.object(unit, 'model', return_value=proposal) as model:
            unit.step()
            self.assertEqual(model.call_args.args[1]['coverage_notes']['duplicate_notes'], failure['notes'])
        unit.checkpoint('coverage', candidate=proposal)
        unit.step()
        self.assertEqual(unit.state['stage'], 'plan_review')
        report = pipeline.read(unit.directory / 'coverage-0.json')
        self.assertEqual(report['errors'], [])
        notes = report['notes']
        self.assertEqual(len(notes), 4, notes)
        self.assertTrue(any('F.near looks like U0.1 (F.established), dependency overlap 0.90' in n for n in notes))
        self.assertTrue(any('F.near looks like draft child of U0.2 (F.draft), dependency overlap 0.90' in n for n in notes))
        self.assertTrue(any('F.same looks like U0.1 (F.established), dependency overlap 0.00' in n for n in notes))
        self.assertTrue(any('F.subset' in n and 'all direct project dependencies are children of U0.1' in n
                            for n in notes))
        reviewer = unit.plan_review_payload()['coverage_notes']
        self.assertEqual(reviewer['duplicate_notes'], notes)
        self.assertEqual(reviewer['unit_bindings'], {'F.draft': DRAFT, 'F.established': ESTABLISHED})
        with patch.object(unit, 'model', return_value=dict(decision='revise', feedback='Revise.')):
            unit.step()
        with patch.object(unit, 'model', return_value=proposal) as model:
            unit.step()
            self.assertEqual(model.call_args.args[1]['coverage_notes']['duplicate_notes'], notes)
        unit.step()
        with patch.object(unit, 'model', return_value=dict(decision='approve', feedback='')):
            unit.step()
        with patch.object(unit, 'model', return_value=dict(paper='Draft.', gaps=[])) as model:
            unit.step()
            self.assertEqual(model.call_args.args[0], 'prover')
            payload = json.dumps(model.call_args.args[1])
            for marker in (ESTABLISHED, DRAFT, 'Possible duplicate', 'coverage_notes'):
                self.assertNotIn(marker, payload)

    def test_direct_dependencies_read_once(self):
        extra = 1000
        setup_map(self.index, extra)
        repo = store.Store()
        with repo.connect() as db:
            for i in range(extra):
                repo._insert_unit(db, f'U0.{i + 3}', [f'F.extra{i}'], 'active', {})
        with nav.open_map() as proof, patch.object(proof, 'neighbors', wraps=proof.neighbors) as neighbors:
            children = {name: proof.resolve(name) for name in ('F.near', 'F.unrelated')}
            notes = coverage.duplicate_notes(proof, children, proof.resolve(ROOT))
            visited = [call.args[0] for call in neighbors.call_args_list]
        self.assertEqual(len(visited), extra + 7)
        self.assertEqual(len(set(visited)), len(visited))
        self.assertEqual(len(notes), 2, notes)


if __name__ == '__main__':
    main(verbosity=2)
