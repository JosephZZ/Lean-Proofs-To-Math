"""Mock-only acceptance coverage for run-local navigation presentation."""
from argparse import Namespace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import model_client
import nav
from obs import observation
import pipeline
from rebuild import BASE
import source
import store
from test_b import setup_map, split
from watch import inspect, records


class NavigationPresentation(unittest.TestCase):
    def test_folds_and_notes_across_resume(self):
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
            root = Path(temp)
            index, project = root / 'map', root / 'project'
            setup_map(index, project, presentation=True)
            shells = ['Demo.outer', 'Demo.wrap', 'Demo.inner']
            books = ['Demo.bookA', 'Demo.bookB']
            child = dict(name='Demo.child', importance=2, role='Use the child theorem.',
                         statement='True holds.', precise_statement='For every type, True holds.')
            rows = ([dict(name=name, destination='shell') for name in shells]
                    + [dict(name=name, destination='bookkeeping') for name in books]
                    + [dict(name=child['name'], destination='child_unit', target=child['name'])])
            plan = split(children=[child], rows=rows,
                         library=[dict(name=name, library='bookkeeping', text='Routine step.') for name in books])
            approve = dict(decision='approve', feedback='Approved.')
            draft = dict(paper='The child theorem supplies the result.', gaps=[])
            repeated = ['note', 'child', 'Earlier working note.']
            commands = ([repeated] * 11 + [['note', 'child', f'Working note {n}.'] for n in range(3)]
                        + [['note', 'Fixture', 'Module working note.'],
                           ['note', 'U0', 'Parent module note.']])
            mock = root / 'mock.json'
            mock.write_text(json.dumps({
                'U0:split:splitter:nav:0': {'nav': commands}, 'U0:split:splitter': plan,
                'U0:plan_review:plan_review': approve, 'U0:prover:prover': draft,
                'U0.1:split:splitter:nav:0': {'nav': [['find', 'child']]},
                'U0.1:split:splitter': split(rows=[dict(name='bridge', destination='theorem_library')],
                                            library=[dict(name='bridge', library='theorems', text='True holds.')]),
                'U0.1:plan_review:plan_review:nav:0': {'nav': [['stmt', 'child']]},
                'U0.1:plan_review:plan_review': approve, 'U0.1:prover:prover': draft,
            }))
            args = Namespace(run='test', lang='en', mock=mock, only='U0', parallel=1,
                             max_units=None, resume_paused=False, crash_after='U0:prover')
            run = root / 'runs/test'
            repo = store.Store()
            payloads = {}
            original_model = pipeline.Unit.model

            def record_model(unit, role, payload):
                payloads[unit.uid, role] = payload
                return original_model(unit, role, payload)

            def navigate(role, *words):
                result = model_client.navigate(role, list(words), env)
                return json.loads(result['output'])

            def members(listing):
                wrapper, bookkeeping = listing
                self.assertEqual(wrapper['display'], 'Demo.outer (folded, 3 layers) → Demo.child')
                self.assertEqual(wrapper['unfold'], 'Demo.outer')
                self.assertEqual(bookkeeping['display'],
                                 f'bookkeeping: 2 items (unfold {bookkeeping["unfold"]})')
                return wrapper, bookkeeping

            with patch.object(pipeline, 'BASE', root), patch.object(pipeline, 'INDEX', index), \
                 patch.object(pipeline, 'PROJECT', project), patch.object(source, 'PROJECT', project), \
                 patch.object(nav, 'INDEX', index), patch.object(pipeline.pin, 'INDEX', index), \
                 patch.object(store, 'DB', root / 'unused.sqlite'), \
                 patch.object(pipeline.subprocess, 'check_output', return_value='fixture'), \
                 patch.object(model_client, 'call', side_effect=AssertionError('live call')), \
                 patch.object(pipeline.Unit, 'model', record_model):
                self.addCleanup(source.source_lines.cache_clear)
                self.addCleanup(source.lean_metadata.cache_clear)
                with self.assertRaisesRegex(RuntimeError, 'Simulated crash at U0:prover'):
                    pipeline.execute(args)
                env = pipeline.configure(run) | {'RH_V2_STAGE': 'skeleton'}
                map_hash = pipeline.digest(run / 'map/index.sqlite')
                uses = navigate('splitter', 'uses', 'riemannHypothesis')
                wrapper, bookkeeping = members(uses['groups'][0]['names'])
                self.assertTrue(wrapper['provisional'])
                list_id = bookkeeping['unfold']
                self.assertTrue(bookkeeping['provisional'])
                obs = observation('U0', allow_lean=False)
                self.assertEqual(members(obs['rows']['6'])[1]['unfold'], list_id)
                self.assertEqual(members(obs['rows']['5']['exits'][1:])[0]['unfold'], shells[0])
                self.assertIn(wrapper['display'], obs['rows']['10'])
                self.assertNotIn('Demo.inner |', obs['rows']['10'])
                self.assertEqual(obs['rows']['2']['file_notes'],
                                 ['note (unverified, splitter @ U0): Module working note.'])
                self.assertEqual([row['name'] for row in navigate('plan_review', 'unfold', shells[0])['layers']],
                                 shells)
                self.assertEqual([row['name'] for row in navigate('editor', 'unfold', list_id)['items']], books)
                self.assertEqual(navigate('editor', 'path', 'riemannHypothesis', 'child')['path'][1]['display'],
                                 wrapper['display'])
                self.assertEqual(members(navigate('editor', 'stmt', *shells, *books))[1]['unfold'], list_id)
                self.assertEqual(navigate('splitter', 'find', 'book')[0]['unfold'], list_id)
                self.assertIn('folded, 1 layers', json.dumps(navigate('editor', 'usedby', 'child')))
                with nav.open_map() as proof, repo.connect() as db:
                    providers = nav.present_navigation('providers', proof.providers('child'), proof, repo, db)
                    self.assertEqual(providers['applications'][0]['display'],
                                     'Demo.inner (folded, 1 layers) → Demo.child')
                raw_uses = navigate('lean_prover', 'uses', 'riemannHypothesis')
                self.assertEqual([item['name'] for item in raw_uses['groups'][0]['names']], [shells[0], *books])
                self.assertNotIn('Working note', json.dumps(navigate('lean_prover', 'find', 'child')))
                for role in ('prover', 'lean_prover', 'back_translation'):
                    for command in ('note', 'unfold'):
                        with self.assertRaisesRegex(ValueError, 'outside role permissions'):
                            model_client.navigate(role, [command, 'child'], env)
                self.assertEqual(pipeline.digest(run / 'map/index.sqlite'), map_hash)

                # Recover an approval checkpoint whose registry write was interrupted.
                with repo.connect() as db:
                    db.execute('DELETE FROM provisional_folds')
                args.crash_after = 'U0:close'
                with self.assertRaisesRegex(RuntimeError, 'Simulated crash at U0:close'):
                    pipeline.execute(args)
                with repo.connect() as db:
                    self.assertEqual(repo.nav_folds(db)[shells[0]], ('shell', True))
                args.crash_after = None
                pipeline.execute(args)
                with repo.connect() as db:
                    self.assertEqual(repo.nav_folds(db)[shells[0]], ('shell', False))
                    self.assertEqual(repo.nav_folds(db)[books[0]], ('bookkeeping', False))
                    self.assertEqual(db.execute('SELECT count(*) FROM nav_notes').fetchone()[0], len(commands))
                self.assertEqual(navigate('splitter', 'unfold', list_id)['items'][0]['name'], books[0])
                args.only = None
                pipeline.execute(args)

                expected = [f'note (unverified, splitter @ U0): Working note {n}.' for n in (2, 1, 0)]
                later_nav = sorted((run / 'units/U0.1').glob('nav-*.json'))
                splitter, reviewer = [json.loads(pipeline.read(path)[0]['output']) for path in later_nav]
                self.assertEqual(splitter[0]['notes'], expected)
                self.assertEqual(reviewer['notes'], expected)
                for role in ('splitter', 'plan_review'):
                    obs = payloads['U0.1', role]['observation']
                    self.assertEqual(obs['rows']['2']['notes'], expected)
                    self.assertIn('Demo.inner (folded, 1 layers) → Demo.child',
                                  json.dumps(obs['rows']['7'], ensure_ascii=False))
                for uid in ('U0', 'U0.1'):
                    self.assertNotIn('Working note', json.dumps(payloads[uid, 'prover']))
                note_events = [event for event in records(run / 'units/U0/events.jsonl') if event['action'] == 'note']
                self.assertEqual(len(note_events), len(commands))
                self.assertEqual(note_events[-1]['note']['run'], run.name)
                self.assertIn(f'notes={len(commands)}', inspect(run))
                self.assertEqual(records(run / 'alarms.jsonl'), [])
                unit = pipeline.Unit(run, 'U0.1', args, env, None)
                note = ['note', 'child', 'Review working note.']
                first = unit.navigate('plan_review', note, 99, 0, 0)['output']
                replay = unit.navigate('plan_review', note, 99, 0, 0)['output']
                self.assertEqual(first, replay)
                self.assertEqual(first['note']['role'], 'plan_review')
                self.assertIn('note (unverified, plan_review @ U0.1): Review working note.',
                              navigate('splitter', 'stmt', 'child')['notes'])
                self.assertIn('notes=1', inspect(run))
                self.assertIn('1–300 characters', unit.navigate(
                    'editor', ['note', 'child', 'x' * 301], 99, 0, 0)['output'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
