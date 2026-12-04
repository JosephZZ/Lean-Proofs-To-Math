"""Acceptance tests for cited results with mock model calls and a real Lean name check."""
from argparse import Namespace
from array import array
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from jsonschema import ValidationError

import model_client
import nav
import pipeline
from rebuild import BASE
import source
import store
import verify_known
from test_b import edit, setup_map, split
from watch import inspect, known_counts, records


def cited_map(index, project):
    setup_map(index, project, presentation=True)
    # bookA has a path through outer and a direct path from the run root.
    forward = ([4, 6, 8, 9], [2], [], [], [5], [7, 8], [], [1], [], [])
    reverse = [[node for node, uses in enumerate(forward) if i in uses] for i in range(len(forward))]
    packed = array('I', [len(forward), sum(map(len, forward))])
    for adjacency in (forward, reverse):
        packed.extend(sum(map(len, adjacency[:i])) for i in range(len(forward) + 1))
        packed.extend(node for uses in adjacency for node in uses)
    flags = bytes(node != 3 for node in range(len(forward)))
    (index / 'uses.bin').write_bytes(packed.tobytes() + flags + bytes(-len(flags) % 4))
    tree = [(0, None, 9), (4, 0, 5), (5, 4, 4), (7, 5, 3), (1, 7, 2), (2, 1, 1),
            (6, 0, 1), (8, 0, 1), (9, 0, 1)]
    with sqlite3.connect(index / 'index.sqlite') as db:
        for table in ('unit', 'raw_unit', 'dom', 'membership'):
            db.execute(f'DELETE FROM {table}')
        for position, (node, parent, size) in enumerate(tree):
            for table in ('unit', 'raw_unit'):
                db.execute(f'INSERT INTO {table} VALUES (?,?,?,?,?,?)',
                           (node, parent, size, 1, 'unit', json.dumps([node])))
            db.execute('INSERT INTO dom VALUES (?,?,?,?,?,?,?)', (node, parent, position, size, size, 1, node))
            db.execute('INSERT INTO membership VALUES (?,?)', (node, node))


class CitedResults(unittest.TestCase):
    def test_verifier_transport_allows_only_web_and_statement_navigation(self):
        events = [dict(type='thread.started', thread_id='fixture'),
                  dict(type='item.completed', item=dict(type='web_search', query='reference')),
                  dict(type='item.completed', item=dict(type='agent_message', text='{"nav":[["stmt","True"]]}'))]
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            (directory / 'trace').touch()
            process = subprocess.CompletedProcess([], 0, stdout='\n'.join(map(json.dumps, events)), stderr='')
            with patch.object(model_client.subprocess, 'run', return_value=process) as cli:
                event = Mock()
                answer, _, _ = model_client.call('verifier', {}, None, directory, 'en', event, 'trace')
                event.assert_any_call('web_search', 'Codex reported web search', cli_event='item.completed',
                                      item_type='web_search', query='reference')
                self.assertEqual(answer, {'nav': [['stmt', 'True']]})
                command = cli.call_args.args[0]
                for option in ('web_search="live"', 'features.shell_tool=false',
                               'model_reasoning_effort="high"', 'gpt-6.2-sol'):
                    self.assertIn(option, command)
                self.assertFalse(any(opt.startswith('features.web_search') for opt in command))
                for role in ('splitter', 'prover', 'lean_prover', 'back_translation'):
                    with self.subTest(role=role), self.assertRaisesRegex(RuntimeError, 'Unauthorized tool activity'):
                        model_client.call(role, {}, None, directory, 'en', lambda *a, **k: None, 'trace')
                    self.assertIn('web_search="disabled"', cli.call_args.args[0])
                events[1]['item'] = {'type': 'command_execution', 'command': 'blocked'}
                process.stdout = '\n'.join(map(json.dumps, events))
                with self.assertRaisesRegex(RuntimeError, 'Unauthorized tool activity'):
                    model_client.call('verifier', {}, None, directory, 'en', lambda *a, **k: None, 'trace')
        for command in ('proof', 'uses', 'lib', 'find', 'note', 'unfold', 'check'):
            with self.subTest(command=command), self.assertRaisesRegex(ValueError, 'outside role permissions'):
                model_client.navigate('verifier', [command, 'True'], {})

    def test_plan_schemas_require_kind_specific_locators(self):
        for role in ('splitter', 'editor'):
            for kind, field in [('mathlib', 'mathlib_name'), ('paper', 'theorem_ref'), ('book', 'theorem_ref')]:
                with self.subTest(role=role, kind=kind):
                    claim = dict(kind=kind, citation='Source')
                    child = dict(name='Proof.lemma', statement='True holds.', precise_statement='True holds.',
                                 role='Supplies a premise.', importance=2, known_claim=claim)
                    plan = split(children=[child])
                    response = plan if role == 'splitter' else edit(replacement=plan)
                    with self.assertRaises(ValidationError):
                        pipeline.validate_answer(role, response)
                    claim[field] = 'Locator'
                    self.assertEqual(pipeline.validate_answer(role, response), response)
                    del child['known_claim']
                    self.assertEqual(pipeline.validate_answer(role, response), response)

    def test_known_workflow_and_shared_dependencies(self):
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
            root = Path(temp)
            index, project = root / 'map', root / 'project'
            cited_map(index, project)
            real_project = source.PROJECT
            mathlib = dict(kind='mathlib', citation='Mathlib', mathlib_name='True.intro')
            missing = mathlib | dict(mathlib_name='V2LMissingDeclaration')
            paper = dict(kind='paper', citation='A. Writer, Sample Results, 2001', theorem_ref='Theorem 4')
            children = []
            for name, grade, claim in [('Demo.outer', 5, mathlib), ('Demo.bookA', 4, paper),
                                       ('Demo.bookB', 3, missing), ('Demo.math', 2, None)]:
                child = dict(name=name, importance=grade, role='Supplies a premise.',
                             statement='True holds.', precise_statement='The proposition True holds.')
                if claim:
                    child['known_claim'] = claim
                children.append(child)
            plan = split(children=children, rows=[dict(name=child['name'], destination='child_unit',
                                                       target=child['name']) for child in children])
            replacement = deepcopy(plan)
            replacement['children'][0]['name'] = 'outer'
            replacement['children'][0].pop('known_claim')
            replacement['children'][1]['known_claim'] = paper | {'theorem_ref': 'Theorem 5'}
            fixture = {'U0:split:splitter': plan, 'U0:split:splitter:revision': replacement,
                       'U0:plan_review:plan_review': [dict(decision='revise', feedback='Improve the references.'),
                                                      dict(decision='approve', feedback='Complete.')]}
            for uid in ('U0', 'U0.4', 'U0.2'):
                fixture.setdefault(f'{uid}:plan_review:plan_review', dict(decision='approve', feedback='Complete.'))
                fixture[f'{uid}:prover:prover'] = dict(paper='The premises imply the result.', gaps=[])
                fixture.setdefault(f'{uid}:split:splitter', split())
            mock = root / 'fixture.json'
            pipeline.save(mock, fixture)
            run = root / 'runs/test'
            args = Namespace(run='test', lang='en', mock=mock, only='U0', parallel=1,
                             max_units=0, resume_paused=False, crash_after=None)
            exact = dict(verdict='exact',
                         source=dict(kind='mathlib', citation='Mathlib', theorem_ref='Mathlib: `_root_. True . intro`'),
                         evidence='The checked declaration has type True.', mismatch_notes='')
            paper_exact = dict(verdict='exact', source=paper, evidence='Theorem 5 establishes True.', mismatch_notes='')
            different = paper_exact | dict(verdict='different', evidence='A distinct proposition.', mismatch_notes='Differs.')
            payloads = []
            paper_calls = 0

            def verifier(role, payload, session, directory, lang, event, trace):
                nonlocal paper_calls
                self.assertEqual(role, 'verifier')
                payloads.append(payload)
                if 'navigation_results' in payload:
                    self.assertEqual(session, 'continued')
                    return different, session, {}
                self.assertIsNone(session)
                if payload['known_claim']['kind'] == 'mathlib':
                    return exact, 'mathlib', {}
                paper_calls += 1
                if paper_calls == 2:
                    event('web_search', 'Observed', cli_event='item.completed', item_type='web_search')
                    return {'nav': [['stmt', 'Demo.bookA']]}, 'continued', {}
                return paper_exact, 'paper', {}

            def check_mathlib(*names, **kwargs):
                with patch.object(source, 'PROJECT', real_project):
                    return source.mathlib_check(*names, **kwargs)

            def navigate(role, *words):
                return json.loads(model_client.navigate(role, list(words), env)['output'])

            with patch.object(pipeline, 'BASE', root), patch.object(pipeline, 'INDEX', index), \
                 patch.object(pipeline, 'PROJECT', project), patch.object(source, 'PROJECT', project), \
                 patch.object(nav, 'INDEX', index), patch.object(pipeline.pin, 'INDEX', index), \
                 patch.object(store, 'DB', root / 'unused.sqlite'), \
                 patch.object(pipeline.subprocess, 'check_output', return_value='fixture'), \
                 patch.object(model_client, 'call', side_effect=verifier) as calls, \
                 patch.object(verify_known, 'mathlib_check', side_effect=check_mathlib):
                self.addCleanup(source.source_lines.cache_clear)
                self.addCleanup(source.lean_metadata.cache_clear)
                pipeline.execute(args)
                env = pipeline.configure(run) | {'RH_V2_STAGE': 'skeleton'}
                repo = store.Store()
                probe = pipeline.Unit(run, 'U0', args, env, fixture)
                probe.state.update(stage='editor', plan=plan)
                edited, errors = probe.confirm(edit(replacement=replacement))
                self.assertEqual(errors, [])
                self.assertEqual(edited['children'][0]['known_claim'], mathlib)
                self.assertEqual(edited['children'][1]['known_claim']['theorem_ref'], 'Theorem 5')
                self.assertNotIn('known_claim', replacement['children'][0])

                args.max_units = None
                pipeline.execute(args)
                self.assertEqual(pipeline.queue(run, None), ['U0.4'])
                self.assertEqual(pipeline.queue(run, 'U0.1'), [])
                for uid in ('U0.1', 'U0.2', 'U0.3'):
                    self.assertEqual(repo.unit(uid)['status'], 'claimed_known')
                    self.assertFalse((run / 'units' / uid / 'state.json').exists())
                self.assertEqual(repo.unit('U0.1')['known_claim'], mathlib)
                self.assertEqual(repo.unit('U0.2')['known_claim']['theorem_ref'], 'Theorem 5')
                self.assertEqual(known_counts(run), (3, 7, 0, 0, 0))
                with repo.read() as db:
                    self.assertIsNone(repo.cited_entry('Demo.outer', db))
                    self.assertIsNone(repo.known_fold('Demo.wrap', db))
                original_pins = pipeline.read(run / 'manifest.json')['pin_log']
                self.assertEqual(pipeline.read(run / 'manifest.json')['models']['verifier'], 'gpt-6.2-sol')

                args.only = 'U0.4'
                pipeline.execute(args)
                self.assertEqual(repo.unit('U0.4')['status'], 'skeleton')
                calls.assert_not_called()
                # Model a separate unit whose theorem lies inside outer's exclusive subtree.
                with repo.connect() as db:
                    repo._insert_unit(db, 'U0.9', ['Demo.child'], 'active', {'importance': 3})
                self.assertEqual(known_counts(run), (3, 5, 0, 0, 0))

                _, results = verify_known.execute('test', 2)
                self.assertEqual(results, [('U0.1', 'exact', 'known_confirmed'),
                                           ('U0.2', 'unverifiable', 'claimed_known'),
                                           ('U0.3', 'unverifiable', 'claimed_known')])
                known = repo.unit('U0.1')
                self.assertEqual(known['used_units'], [])
                entry = known['known_verification']
                self.assertEqual(entry['evidence'], exact['evidence'])
                self.assertEqual(entry['source']['theorem_ref'], 'True.intro')
                self.assertEqual(entry['declaration_count'], 2)
                self.assertEqual(entry, {field: navigate('editor', 'lib', 'Demo.outer')['cited_result'][field]
                                         for field in entry})
                stages = [event['stage'] for event in records(run / 'units/U0.1/events.jsonl')
                          if event['action'] == 'stage']
                self.assertEqual(stages, ['known_verify'])
                self.assertTrue(any(event.get('theorem') == 'Demo.child' and event['action'] == 'warning'
                                    for event in records(run / 'units/U0.1/events.jsonl')))
                self.assertEqual(pipeline.read(run / 'manifest.json')['pin_log'], original_pins)
                checked = next(payload for payload in payloads if 'mathlib_signature' in payload)
                self.assertEqual(checked['mathlib_signature'], 'True.intro : True')
                self.assertIn('theorem outer : True', checked['lean_signature'])
                self.assertEqual(checked['precise_statement'], children[0]['precise_statement'])

                explicit = navigate('splitter', 'stmt', 'Demo.outer', 'Demo.wrap', 'Demo.bookA', 'Demo.child', 'bridge')
                self.assertEqual([item['name'] for item in explicit],
                                 ['Demo.outer', 'Demo.wrap', 'Demo.bookA', 'Demo.child', 'bridge'])
                self.assertIn('inside known result Mathlib True.intro', explicit[1]['annotation'])
                for item in (explicit[0], *explicit[2:]):
                    self.assertNotIn('inside known result', item['annotation'])
                with nav.open_map() as proof, repo.read() as db:
                    data = nav.annotate(proof.source_record('Demo.wrap', nav.THEOREMS), repo, db)
                    printed = nav.present_navigation('proof', data, proof, repo, db)
                    self.assertIn('inside known result Mathlib True.intro', printed['annotation'])
                    stats = pipeline.observation('U0', stats_cache=run / 'dependency-statistics')['rows']['10']
                    self.assertIn('known (cited): 2 declarations folded', stats)
                folded = navigate('splitter', 'find', 'wrap')[0]
                self.assertEqual(folded['display'], 'known result Mathlib True.intro: 2 declarations, folded')
                items = navigate('editor', 'unfold', folded['unfold'])['items']
                self.assertEqual({item['name'] for item in items}, {'Demo.wrap', 'Demo.inner'})
                path = navigate('plan_review', 'path', 'Demo.outer', 'Demo.bookA')['path']
                self.assertEqual((path[0]['name'], path[-1]['name']), ('Demo.outer', 'Demo.bookA'))
                self.assertNotIn('display', path[0])
                self.assertEqual(path[1]['unfold'], folded['unfold'])
                for role in ('verifier', 'lean_prover'):
                    self.assertNotIn('display', navigate(role, 'stmt', 'Demo.wrap'))

                paper_history = repo.unit('U0.2')['known_verification_history']
                failure, = paper_history
                self.assertEqual(failure['model_verdict'], 'exact')
                self.assertEqual(failure['verdict'], 'unverifiable')
                self.assertIn('No web-search event', failure['mismatch_notes'])
                self.assertEqual(failure['evidence'], paper_exact['evidence'])
                self.assertTrue(failure['time'])
                self.assertIn('could not find', repo.unit('U0.3')['known_verification']['evidence'])
                self.assertEqual(known_counts(run), (2, 2, 1, 2, 0))
                self.assertIn('claimed_known (unconfirmed): 2 units, 2 declarations parked', inspect(run))
                self.assertIn('known_confirmed (cited, confirmed): 1 units', inspect(run))
                self.assertEqual(pipeline.queue(run, None), ['U0.9'])

                with patch.object(verify_known, 'mathlib_check', side_effect=subprocess.TimeoutExpired('lean', 180)):
                    verify_known.execute('test', 2)
                history = repo.unit('U0.2')['known_verification_history']
                self.assertEqual([item['verdict'] for item in history], ['unverifiable', 'different'])
                self.assertEqual(history[-1]['web_search_events'], ['item.completed:web_search'])
                self.assertEqual(next(p['previous_verdicts'] for p in payloads if 'previous_verdicts' in p),
                                 paper_history)
                with patch.object(verify_known, 'mathlib_check', side_effect=FileNotFoundError('lake')):
                    verify_known.execute('test', 2)
                history = repo.unit('U0.2')['known_verification_history']
                self.assertEqual([item['verdict'] for item in history], ['unverifiable', 'different', 'unverifiable'])
                self.assertEqual(payloads[-1]['previous_verdicts'], history[:-1])
                self.assertEqual(history[-1]['web_search_events'], [])
                self.assertEqual(repo.unit('U0.1')['known_verification_history'], known['known_verification_history'])
                for reason, attempt in zip(('timed out', 'lake'), repo.unit('U0.3')['known_verification_history'][1:]):
                    self.assertIn(reason, attempt['evidence'])

                pipeline.unpark('test', 'U0.2')
                self.assertEqual(repo.unit('U0.2')['known_verification_history'], history)
                self.assertEqual(pipeline.queue(run, None), ['U0.2', 'U0.9'])
                self.assertTrue(any(row['action'] == 'unpark' and row['role'] == 'human'
                                    for row in records(run / 'units/U0.2/events.jsonl')))
                args.only = 'U0.2'
                pipeline.execute(args)
                self.assertEqual(repo.unit('U0.2')['status'], 'skeleton')
                self.assertEqual(repo.unit('U0.3')['status'], 'claimed_known')

    def test_resume_pre_v2k_run_with_missing_fields(self):
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
            root = Path(temp)
            index, project = root / 'map', root / 'project'
            cited_map(index, project)
            children = []
            for name in ('Demo.outer', 'Demo.bookA', 'Demo.bookB', 'Demo.math'):
                children.append(dict(name=name, statement='True.', precise_statement='True holds.',
                                     role='Supplies a premise.', importance=2))
            plan = split(children=children, rows=[dict(name=c['name'], destination='child_unit', target=c['name'])
                                                 for c in children])
            responses = {'U0:split:splitter': plan,
                         'U0:plan_review:plan_review': dict(decision='approve', feedback='Complete.'),
                         'U0:prover:prover': dict(paper='True holds.', gaps=[])}
            mock = root / 'fixture.json'
            pipeline.save(mock, responses)
            args = Namespace(run='legacy', lang='en', mock=mock, only='U0', parallel=1, max_units=None,
                             resume_paused=False, crash_after='U0:split', accept_revisions=True)
            with patch.object(pipeline, 'BASE', root), patch.object(pipeline, 'INDEX', index), \
                 patch.object(pipeline, 'PROJECT', project), patch.object(source, 'PROJECT', project), \
                 patch.object(nav, 'INDEX', index), patch.object(pipeline.pin, 'INDEX', index), \
                 patch.object(store, 'DB', root / 'unused.sqlite'), \
                 patch.object(pipeline.subprocess, 'check_output', return_value='fixture'), \
                 patch.object(model_client, 'call', side_effect=AssertionError('live model call')):
                self.addCleanup(source.source_lines.cache_clear)
                self.addCleanup(source.lean_metadata.cache_clear)
                with self.assertRaisesRegex(RuntimeError, 'Simulated crash at U0:split'):
                    pipeline.execute(args)
                run = root / 'runs/legacy'
                manifest_path = run / 'manifest.json'
                manifest = pipeline.read(manifest_path)
                for key in ('models', 'efforts'):
                    del manifest[key]['verifier']
                del manifest['prompt_hashes']['verifier.md']
                del manifest['schema_hashes']['verifier.json']
                pipeline.save(manifest_path, manifest)
                repo = store.Store()
                with repo.connect() as db:
                    row, = db.execute("SELECT record FROM units WHERE id='U0'").fetchone()
                    legacy = {key: value for key, value in json.loads(row).items()
                              if not key.startswith('known_') and key != 'suspected_known'}
                    db.execute("UPDATE units SET record=? WHERE id='U0'", (json.dumps(legacy),))
                    db.execute('DROP TABLE known_folds')
                with repo.read() as db:
                    defaults = repo.unit('U0', db)
                self.assertFalse(defaults['suspected_known'])
                self.assertIsNone(defaults['known_claim'])
                self.assertEqual(defaults['known_verification_history'], [])
                self.assertEqual(pipeline.queue(run, None), ['U0'])
                args.crash_after = None
                pipeline.execute(args)
                self.assertEqual(repo.unit('U0')['status'], 'skeleton')
                self.assertEqual(pipeline.queue(run, None), ['U0.1', 'U0.2', 'U0.3', 'U0.4'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
