"""Mock-only acceptance tests for map doors."""
from argparse import Namespace
from array import array
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import runpy
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

from layout import layout, write_units
import model_client
import nav
import pin
import pipeline
from rebuild import BASE
import source
from test_b import setup_map, split
from watch import inspect


def setup_door_map(index, project):
    setup_map(index, project, presentation=True)
    # outer's two branches share inner and bookB. The initial k-exit
    # group absorbs inner, then compresses with outer into module 2.
    forward = ([1, 4, 6, 8], [], [7, 9], [], [2, 5], [7, 9], [], [], [], [])
    reverse = [[node for node, uses in enumerate(forward) if target in uses]
               for target in range(len(forward))]
    packed = array('I', [len(forward), sum(map(len, forward))])
    for adjacency in (forward, reverse):
        packed.extend(sum(map(len, adjacency[:i])) for i in range(len(adjacency) + 1))
        packed.extend(node for uses in adjacency for node in uses)
    flags = bytes(int(node in {0, 1, 2, 4, 5, 6, 8}) for node in range(len(forward)))
    (index / 'uses.bin').write_bytes(packed.tobytes() + flags + bytes(-len(flags) % 4))
    own = {0: 4, 1: 15, 4: 12, 2: 1, 5: 1, 7: 300, 9: 3000, 6: 299, 8: 310}
    order = list(own)
    parents = {node: parent for parent, nodes in [(None, [0]), (0, [1, 4, 6, 8]), (4, [2, 5, 7, 9])]
               for node in nodes}
    owners = {node: 2 if parents[node] == 4 else node for node in own}
    with sqlite3.connect(index / 'index.sqlite') as db:
        for table in ('unit', 'raw_unit', 'membership', 'dom'):
            db.execute(f'DELETE FROM {table}')
        totals = own.copy()
        sizes = dict.fromkeys(own, 1)
        for node in reversed(order[1:]):
            totals[parents[node]] += totals[node]
            sizes[parents[node]] += sizes[node]
        db.executemany('INSERT INTO dom VALUES (?,?,?,?,?,?,?)',
                       ((node, parents[node], pos, sizes[node], totals[node], own[node], owners[node])
                        for pos, node in enumerate(order)))
        raw = {node: ((node,), (node,), parents[node], totals[node], own[node], 'unit', False)
               for node in (0, 1, 4, 6, 8)}
        shared = [2, 5, 7, 9]
        lines = sum(own[node] for node in shared)
        raw[2] = ((2, 5), shared, 4, lines, lines, 'unit', False)
        write_units(db, raw, raw=True)
        write_units(db, layout(raw, ()))


def modules():
    with nav.open_map() as proof:
        return {row[0]: row[1:] for row in proof.query('SELECT * FROM unit')}


class Doors(unittest.TestCase):
    def test_proposals_establishment_resume_and_unpin(self):
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
            root = Path(temp)
            index, project = root / 'map', root / 'project'
            setup_door_map(index, project)
            run = root / 'runs/test'
            mock = root / 'mock.json'
            child = dict(name='Demo.child', importance=2, role='Use the child theorem.',
                         statement='True holds.', precise_statement='For every type, True holds.')
            dependencies = {'Demo.outer': 'shell', 'bridge': 'theorem_library',
                            'Demo.wrap': 'theorem_library', 'Demo.math': 'theorem_library',
                            'Demo.bookA': 'bookkeeping'}
            plan = split(children=[child],
                         rows=[dict(name='Demo.child', destination='child_unit', target='Demo.child')]
                         + [dict(name=name, destination=destination) for name, destination in dependencies.items()],
                         library=[dict(name=name, library='theorems', text='True holds.')
                                  for name in ('bridge', 'Demo.wrap', 'Demo.math')]
                         + [dict(name='Demo.bookA', library='bookkeeping', text='Routine step.')])
            mock.write_text(json.dumps({
                'U0:split:splitter:nav:0': {'nav': [['door', name] for name in
                                                   ('math', 'unrelated', 'riemannHypothesis', 'bookA')]},
                'U0:split:splitter': plan,
                'U0:plan_review:plan_review:nav:0': {'nav': [['door', name] for name in
                                                          ('inner', 'outer', 'child', 'bookA')]},
                'U0:plan_review:plan_review': dict(decision='approve', feedback='Approved.'),
                'U0:prover:prover': dict(paper='The child theorem supplies the result.', gaps=[]),
            }))
            args = Namespace(run='test', lang='en', mock=mock, only='U0', parallel=1,
                             max_units=None, resume_paused=False, crash_after='U0:prover')
            self.addCleanup(source.source_lines.cache_clear)
            self.addCleanup(source.lean_metadata.cache_clear)
            with patch.object(pipeline, 'BASE', root), patch.object(pipeline, 'INDEX', index), \
                 patch.object(pipeline, 'PROJECT', project), patch.object(source, 'PROJECT', project), \
                 patch.object(nav, 'INDEX', index), patch.object(pin, 'INDEX', index), \
                 patch.object(pipeline.store, 'DB', root / 'unused.sqlite'), \
                 patch.object(pipeline.subprocess, 'check_output', return_value='fixture'), \
                 patch.object(model_client, 'call', side_effect=AssertionError('live call')):
                with self.assertRaisesRegex(RuntimeError, 'Simulated crash at U0:prover'):
                    pipeline.execute(args)
                env = pipeline.configure(run) | {'RH_V2_STAGE': 'skeleton'}
                before = modules()
                self.assertEqual(pipeline.digest(run / 'map/index.sqlite'), pipeline.digest(index / 'index.sqlite'))
                with nav.open_map() as proof:
                    self.assertFalse(proof.path('riemannHypothesis', 'inner')['path'][-1]['exit'])
                outputs = [item['output'] for path in sorted((run / 'units/U0').glob('nav-*.json'))
                           for item in pipeline.read(path)]
                for output in outputs:
                    name = output['proposal']['name']
                    reason = output['proposal']['reason']
                    expected = {'Demo.math': '299 source lines', 'Demo.unrelated': 'outside the dependency closure',
                                'riemannHypothesis': 'current unit theorem', 'Demo.outer': 'registered shell',
                                'Demo.child': 'unit theorem'}
                    if name in expected:
                        self.assertFalse(output['accepted'])
                        self.assertIn(expected[name], reason)
                    elif reason is not None:
                        self.assertEqual(name, 'Demo.bookA')
                        self.assertIn('bookkeeping in this unit', reason)
                self.assertEqual([o['proposal']['name'] for o in outputs if o['accepted']],
                                 ['Demo.bookA', 'Demo.inner'])
                proposal = next(o['proposal'] for o in outputs if o['proposal']['name'] == 'Demo.inner')
                self.assertEqual((proposal['status'], proposal['lines']), ('pending', pin.DOOR_MIN_LINES))
                editor_env = env | dict(RH_V2_NAV_RUN=run.name, RH_V2_NAV_UNIT='U0',
                                        RH_V2_NAV_REQUEST='editor:fixture:1')
                shell = model_client.navigate('editor', ['door', 'outer'], editor_env)['output']
                self.assertIn('registered shell', shell['proposal']['reason'])
                editor_env['RH_V2_NAV_REQUEST'] = 'editor:fixture:2'
                duplicate = model_client.navigate('editor', ['door', 'inner'], editor_env)['output']
                self.assertTrue(duplicate['accepted'])
                self.assertEqual(model_client.navigate('editor', ['door', 'inner'], editor_env)['output'], duplicate)
                self.assertIn('doors proposed=10 accepted=3 applied=0', inspect(run))

                # Recheck against the final plan and roll back both kinds of pin on error.
                original_log = pin.log_pin

                def fail_after_door(*call_args, **kwargs):
                    event = original_log(*call_args, **kwargs)
                    if event['kind'] == 'door':
                        raise RuntimeError('Interrupted pin transaction')
                    return event

                args.crash_after = None
                with patch.object(pin, 'log_pin', side_effect=fail_after_door):
                    with self.assertRaisesRegex(RuntimeError, 'Interrupted pin transaction'):
                        pipeline.execute(args)
                self.assertEqual(modules(), before)
                self.assertIn('doors proposed=10 accepted=3 applied=0', inspect(run))
                self.assertEqual(pipeline.read(run / 'manifest.json')['pin_log'], [])
                with pipeline.store.Store().connect() as db:
                    self.assertIsNone(db.execute("SELECT unit FROM unit_names WHERE name='Demo.child'").fetchone())
                    self.assertEqual(db.execute('SELECT status FROM door_proposals WHERE id=?',
                                                (proposal['id'],)).fetchone(), ('pending',))
                pipeline.execute(args)
                manifest = pipeline.read(run / 'manifest.json')
                unit_pin, door_pin = manifest['pin_log']
                self.assertEqual((unit_pin['name'], unit_pin['kind']), ('Demo.child', 'unit'))
                self.assertEqual((door_pin['name'], door_pin['kind'], door_pin['role'], door_pin['caller_unit']),
                                 ('Demo.inner', 'door', 'plan_review', 'U0'))
                self.assertEqual(manifest['doors'], [door_pin])
                with pipeline.store.Store().connect() as db:
                    self.assertIsNone(db.execute("SELECT unit FROM unit_names WHERE name='Demo.inner'").fetchone())
                    self.assertEqual(db.execute("""
                        SELECT status FROM door_proposals WHERE name='Demo.bookA' ORDER BY id
                    """).fetchall(), [('rejected',), ('rejected',)])
                self.assertIn('doors proposed=10 accepted=1 applied=1', inspect(run))
                listing = model_client.navigate('editor', ['unit', 'inner'], env)['output']
                self.assertEqual(json.loads(listing)['exits'][0]['display'], 'Demo.inner [door]')
                route = model_client.navigate('splitter', ['path', 'riemannHypothesis', 'inner'], env)['output']
                self.assertEqual(json.loads(route)['path'][-1]['exit_kind'], 'door')
                for role in ('prover', 'lean_prover', 'back_translation'):
                    with self.assertRaisesRegex(ValueError, 'outside role permissions'):
                        model_client.navigate(role, ['door', 'inner'], env)
                with self.assertRaisesRegex(ValueError, 'outside role permissions'):
                    model_client.navigate('editor', ['unpin_door', 'inner'], env)
                with self.assertRaisesRegex(ValueError, 'not an active door'):
                    pin.unpin_door('child')

                pinned = modules()
                outside = {node: pinned[node] for node in (0, 1, 6, 8)}
                stdout = io.StringIO()
                with patch.object(sys, 'argv', ['pin.py', 'unpin_door', 'inner', '--run', run.name]), \
                     redirect_stdout(stdout):
                    runpy.run_path(str(BASE / 'py/pin.py'), run_name='__main__')
                event = json.loads(stdout.getvalue())
                self.assertEqual((event['action'], event['kind'], event['scope']), ('unpin', 'door', 'Demo.outer'))
                restored = modules()
                self.assertEqual({node: restored[node] for node in outside}, outside)
                self.assertEqual(restored, before)
                manifest = pipeline.read(run / 'manifest.json')
                self.assertEqual(manifest['doors'], [])
                self.assertEqual(manifest['pin_log'][-1], event)
                self.assertIn('doors proposed=10 accepted=1 applied=1', inspect(run))
                with nav.open_map() as proof:
                    self.assertFalse(proof.path('riemannHypothesis', 'inner')['path'][-1]['exit'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
