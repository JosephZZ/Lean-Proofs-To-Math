"""Acceptance tests for queue claims and confirmed-citation rechecks."""
from argparse import Namespace
from concurrent.futures import ThreadPoolExecutor
import fcntl
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import Mock, patch

from jsonschema import ValidationError

import claim_sweep
import model_client
import nav
import pipeline
from rebuild import BASE
import source
import store
from test_k import cited_map
import verify_known
from watch import append, records


CLAIM = dict(kind='paper', citation='A. Writer, Sample Results, 2001', theorem_ref='Theorem 4')
KNOWN = dict(known=True, known_claim=CLAIM, reason='The stated result appears in Theorem 4.')
UNKNOWN = dict(known=False, reason='No matching result found.')


class SweepFixture(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=BASE / 'tests')))
        index, project = root / 'map', root / 'project'
        cited_map(index, project)
        for module, field, value in (
                (pipeline, 'BASE', root), (pipeline, 'INDEX', index), (pipeline, 'PROJECT', project),
                (source, 'PROJECT', project), (nav, 'INDEX', index), (pipeline.pin, 'INDEX', index),
                (store, 'DB', root / 'unused.sqlite')):
            self.enterContext(patch.object(module, field, value))
        self.enterContext(patch.object(pipeline.subprocess, 'check_output', return_value='fixture'))
        self.addCleanup(source.source_lines.cache_clear)
        self.addCleanup(source.lean_metadata.cache_clear)
        mock = root / 'fixture.json'
        pipeline.save(mock, {'U0.1:split:splitter': dict(self_known_claim=CLAIM, reason=KNOWN['reason'])})
        self.args = Namespace(run='test', lang='en', mock=mock, only=None, parallel=1,
                              max_units=0, resume_paused=False, crash_after=None)
        self.run_dir = pipeline.execute(self.args)
        self.repo = store.Store()
        with self.repo.connect() as db:
            db.execute("UPDATE units SET status='skeleton' WHERE id='U0'")

    def add(self, suffix, name, *, stage=None, status='active', **state):
        uid = f'U0.{suffix}'
        with self.repo.connect() as db:
            self.repo._insert_unit(db, uid, [name], status,
                                   dict(importance=3, statement=f'{name} holds.',
                                        precise_statement='The proposition True holds.',
                                        parent_role='Supplies a premise.'))
        if stage is not None:
            path = self.run_dir / 'units' / uid / 'state.json'
            path.parent.mkdir(parents=True)
            pipeline.save(path, pipeline.initial_state() | state | dict(stage=stage))
        return uid


class Sweep(SweepFixture):
    def test_size_filter_order_and_eligibility(self):
        outer = self.add(1, 'Demo.outer')
        wrap = self.add(2, 'Demo.wrap', stage='split')
        started = self.add(3, 'Demo.child', stage='arrive', scheduler_started=True)
        planned = self.add(4, 'Demo.math', stage='split', plan={'children': []})
        small = self.add(5, 'Demo.bookA')
        draft = self.add(6, 'Demo.bookB', status='draft')
        legacy = self.add(7, 'Demo.inner', stage='split')
        append(self.run_dir / 'units' / legacy / 'events.jsonl', dict(stage='split', action='stage'))
        later = self.add(8, 'bridge', stage='coverage')
        untouched = {path: path.read_bytes() for path in (self.run_dir / 'units').glob('*/state.json')}
        payloads = []
        answers = iter((UNKNOWN, KNOWN, UNKNOWN))

        def claim(role, payload, session, sandbox, lang, event, trace):
            self.assertEqual(role, 'claim')
            self.assertEqual(lang, 'en')
            if 'navigation_results' in payload:
                self.assertEqual(session, 'fixture')
                result = json.loads(payload['navigation_results'][0]['output'])
                self.assertEqual(result['name'], 'Demo.outer')
                self.assertIn(': True', result['text'])
                return UNKNOWN, session, {}
            self.assertIsNone(session)
            payloads.append(payload)
            answer = next(answers)
            if len(payloads) == 1:
                return {'nav': [['stmt', 'Demo.outer']]}, 'fixture', {}
            return answer, 'fixture', {}

        with patch.object(model_client, 'call', side_effect=claim):
            first, = claim_sweep.execute('test', min_lines=0, limit=1)
            second = claim_sweep.execute('test', min_lines=4)
        self.assertEqual((first['unit'], first['status']), (outer, 'not_known'))
        self.assertEqual([(row['unit'], row['status']) for row in second],
                         [(outer, 'claimed_known'), (wrap, 'not_known')])
        self.assertEqual([payload['exclusive_lines'] for payload in payloads], [5, 5, 4])
        self.assertEqual(payloads[0], dict(statement='Demo.outer holds.',
                         precise_statement='The proposition True holds.',
                         lean_signature='theorem outer : True :=', module_path='Fixture',
                         parent_statement='The Riemann Hypothesis holds.',
                         parent_role='Supplies a premise.', exclusive_lines=5))
        unit = self.repo.unit(outer)
        state = pipeline.read(self.run_dir / 'units' / outer / 'state.json')
        self.assertEqual(unit['known_claim'], CLAIM)
        self.assertEqual(state['known_claim'], CLAIM)
        self.assertEqual(unit['known_claim_reason'], KNOWN['reason'])
        self.assertEqual(state['known_claim_reason'], KNOWN['reason'])
        for uid in (wrap, started, planned, small, legacy, later):
            self.assertEqual(self.repo.unit(uid)['status'], 'active')
        self.assertEqual(self.repo.unit(draft)['status'], 'draft')
        for path, content in untouched.items():
            self.assertEqual(path.read_bytes(), content)
        self.assertFalse((self.run_dir / 'units' / small / 'state.json').exists())
        self.assertEqual(records(self.run_dir / 'claim_sweep.jsonl'), [first, *second])

    def test_scheduler_revalidates_a_stale_queue(self):
        first = self.add(1, 'Demo.outer')
        second = self.add(2, 'Demo.wrap')
        queue_ready, resume = Event(), Event()
        real_queue = pipeline.queue
        dispatched = []
        self.args.max_units = 1

        def stale_queue(run, only, *order):
            pending = real_queue(run, only, *order)
            self.assertEqual(pending, [first, second])
            queue_ready.set()
            self.assertTrue(resume.wait(10))
            return pending

        sweep_cli = """
from pathlib import Path
import sys
from unittest.mock import patch
import claim_sweep
import model_client
import pipeline
import source
from test_m import KNOWN

pipeline.BASE = Path(sys.argv.pop(1))
source.PROJECT = Path(sys.argv.pop(1))
with patch.object(model_client, 'call', return_value=(KNOWN, 'fixture', {})):
    claim_sweep.main()
"""
        with patch.object(pipeline, 'queue', side_effect=stale_queue), \
             patch.object(pipeline.Unit, 'run_unit', lambda unit: dispatched.append(unit.uid)), \
             ThreadPoolExecutor() as pool:
            scheduler = pool.submit(pipeline.execute, self.args)
            try:
                self.assertTrue(queue_ready.wait(10))
                result = subprocess.run([sys.executable, '-B', '-c', sweep_cli, str(pipeline.BASE),
                                         str(source.PROJECT), 'test', '--limit', '1'],
                                        cwd=BASE / 'tests', capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stderr)
                outcome, = records(self.run_dir / 'claim_sweep.jsonl')
                self.assertEqual(outcome['status'], 'claimed_known')
            finally:
                resume.set()
            scheduler.result(timeout=10)
        self.assertEqual(dispatched, [second])
        state = pipeline.read(self.run_dir / 'units' / first / 'state.json')
        self.assertFalse(state.get('scheduler_started'))

    def test_started_during_model_call_is_skipped(self):
        uid = self.add(1, 'Demo.outer')
        checking, started, resume = Event(), Event(), Event()
        self.args.max_units = 1

        def claim(*args):
            checking.set()
            self.assertTrue(started.wait(10))
            return KNOWN, 'fixture', {}

        def run_unit(unit):
            self.assertEqual(unit.uid, uid)
            started.set()
            self.assertTrue(resume.wait(10))

        with patch.object(model_client, 'call', side_effect=claim), \
             patch.object(pipeline.Unit, 'run_unit', run_unit), ThreadPoolExecutor() as pool:
            sweep = pool.submit(claim_sweep.execute, 'test', 2)
            try:
                self.assertTrue(checking.wait(10))
                scheduler = pool.submit(pipeline.execute, self.args)
                decision, = sweep.result(timeout=10)
            finally:
                resume.set()
            scheduler.result(timeout=10)
        self.assertEqual((decision['known'], decision['status']), (True, 'skipped'))
        unit = self.repo.unit(uid)
        self.assertEqual(unit['status'], 'active')
        self.assertIsNone(unit['known_claim'])
        self.assertIsNone(unit['known_claim_reason'])
        self.assertTrue(pipeline.read(self.run_dir / 'units' / uid / 'state.json')['scheduler_started'])

    def test_legacy_scheduler_blocks_parking(self):
        uid = self.add(1, 'Demo.outer')
        with (self.run_dir / 'run.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaisesRegex(RuntimeError, 'without V2-M scheduler support'):
                claim_sweep.execute('test')
        self.assertEqual(self.repo.unit(uid)['status'], 'active')
        self.assertFalse((self.run_dir / 'claim_sweep.jsonl').exists())

    def test_self_claim_skips_coverage_and_can_be_unparked(self):
        uid = self.add(1, 'Demo.outer')
        directory = self.run_dir / 'units' / uid
        manifest_path = self.run_dir / 'manifest.json'
        manifest = pipeline.read(manifest_path)
        for field in ('models', 'efforts'):
            del manifest[field]['claim']
        del manifest['prompt_hashes']['claim.md']
        del manifest['schema_hashes']['claim.json']
        pipeline.save(manifest_path, manifest)
        self.args.accept_revisions = True
        self.args.max_units = 1
        with patch.object(pipeline.Unit, 'review', side_effect=AssertionError('coverage called')):
            pipeline.execute(self.args)
        self.assertEqual(pipeline.read(manifest_path)['models']['claim'], 'gpt-6.2-sol')
        unit = self.repo.unit(uid)
        self.assertEqual(unit['status'], 'claimed_known')
        self.assertEqual(unit['known_claim'], CLAIM)
        self.assertEqual(unit['known_claim_reason'], KNOWN['reason'])
        self.assertEqual(unit['used_units'], [])
        self.assertEqual(pipeline.queue(self.run_dir, None), [])
        self.assertFalse(list(directory.glob('coverage-*.json')))
        self.assertEqual([row['stage'] for row in records(directory / 'events.jsonl')
                          if row['action'] == 'stage'], ['arrive', 'split'])
        pipeline.unpark('test', uid)
        state = pipeline.read(directory / 'state.json')
        self.assertEqual(state['serial'], 1)
        self.assertEqual(state['stage'], 'split')
        self.assertEqual(pipeline.queue(self.run_dir, None), [uid])

    def test_recheck_keeps_or_unfolds_the_confirmed_result(self):
        uid = self.add(1, 'Demo.outer')
        with patch.object(model_client, 'call', return_value=(KNOWN, 'fixture', {})):
            claim_sweep.execute('test')
        answers = iter(('exact', 'special_case_of_source', 'different'))
        histories = []

        def verifier(role, payload, session, sandbox, lang, event, trace):
            self.assertEqual(role, 'verifier')
            self.assertIsNone(session)
            event('web_search', 'Observed', cli_event='item.completed', item_type='web_search')
            histories.append(payload.get('previous_verdicts', []))
            return dict(verdict=next(answers), source=CLAIM, evidence='Reference checked.',
                        mismatch_notes=''), 'fixture', {}

        with patch.object(model_client, 'call', side_effect=verifier):
            verify_known.execute('test', 1)
            _, results = verify_known.execute('test', 1, uid)
            self.assertEqual(results, [(uid, 'special_case_of_source', 'known_confirmed')])
            with self.repo.read() as db:
                self.assertEqual(self.repo.known_fold('Demo.wrap', db), uid)
                self.assertIsNotNone(self.repo.cited_entry('Demo.outer', db))
            _, results = verify_known.execute('test', 1, uid)
            self.assertEqual(results, [(uid, 'different', 'claimed_known')])
            with self.assertRaisesRegex(ValueError, 'not a known-confirmed unit'):
                verify_known.execute('test', 1, uid)
        unit = self.repo.unit(uid)
        history = unit['known_verification_history']
        self.assertEqual([row['verdict'] for row in history], ['exact', 'special_case_of_source', 'different'])
        self.assertEqual(histories, [[], history[:1], history[:2]])
        self.assertEqual(unit['known_claim'], CLAIM)
        self.assertEqual(unit['status'], 'claimed_known')
        self.assertEqual(pipeline.queue(self.run_dir, None), [])
        with self.repo.read() as db:
            self.assertIsNone(self.repo.known_fold('Demo.wrap', db))
            self.assertIsNone(self.repo.cited_entry('Demo.outer', db))


class ClaimRole(unittest.TestCase):
    def test_schema_and_transport_permissions(self):
        for action in ('stmt', 'def', 'find', 'uses'):
            pipeline.validate_answer('claim', {'nav': [[action, 'True']]})
        for action in ('proof', 'check', 'door', 'note', 'unfold'):
            with self.assertRaises(ValidationError):
                pipeline.validate_answer('claim', {'nav': [[action, 'True']]})
            with self.assertRaisesRegex(ValueError, 'outside role permissions'):
                model_client.navigate('claim', [action, 'True'], {})
        for shape in (dict(known=True, known_claim=CLAIM),
                      UNKNOWN | dict(known_claim=CLAIM), dict(known=1, reason='Invalid')):
            with self.assertRaises(ValidationError):
                pipeline.validate_answer('claim', shape)
        with self.assertRaises(ValidationError):
            pipeline.validate_answer('splitter', dict(self_known_claim=dict(kind='paper', citation='A book.'),
                                                     reason='Missing locator.'))
        events = [dict(type='thread.started', thread_id='fixture'),
                  dict(type='item.completed', item=dict(type='web_search', query='reference')),
                  dict(type='item.completed', item=dict(type='agent_message', text=json.dumps(KNOWN)))]
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            (directory / 'trace').touch()
            process = subprocess.CompletedProcess([], 0, stdout='\n'.join(map(json.dumps, events)), stderr='')
            with patch.object(model_client.subprocess, 'run', return_value=process) as cli:
                event = Mock()
                answer, _, _ = model_client.call('claim', {}, None, directory, 'en', event, 'trace')
                self.assertEqual(answer, KNOWN)
                event.assert_any_call('web_search', 'Codex reported web search', cli_event='item.completed',
                                      item_type='web_search', query='reference')
                command = cli.call_args.args[0]
                for option in ('web_search="live"', 'features.shell_tool=false',
                               'model_reasoning_effort="high"', 'gpt-6.2-sol'):
                    self.assertIn(option, command)
                events[1]['item'] = dict(type='command_execution', command='blocked')
                process.stdout = '\n'.join(map(json.dumps, events))
                with self.assertRaisesRegex(RuntimeError, 'Unauthorized tool activity by claim'):
                    model_client.call('claim', {}, None, directory, 'en', event, 'trace')


if __name__ == '__main__':
    unittest.main(verbosity=2)
