"""Acceptance tests for established branch claims and scheduler races."""
from concurrent.futures import ThreadPoolExecutor
import subprocess
import sys
from threading import Event
import unittest
from unittest.mock import patch

import claim_sweep
import model_client
import pipeline
from rebuild import BASE
import source
from test_m import CLAIM, KNOWN, UNKNOWN, SweepFixture
import verify_known
from watch import inspect, known_counts, records


class EstablishedSweep(SweepFixture):
    def sweep(self):
        with patch.object(model_client, 'call', return_value=(KNOWN, 'fixture', {})):
            decision, = claim_sweep.execute('test', established=True)
        return decision

    def test_ranks_established_branches_with_waiting_descendants(self):
        outer = self.add(1, 'Demo.outer', status='skeleton')
        wrap = self.add('1.1', 'Demo.wrap', status='skeleton')
        self.add('1.1.1', 'Demo.inner')
        passed = self.add(2, 'Demo.bookA', status='passed')
        self.add('2.1', 'Demo.math')
        old = self.add(3, 'Demo.child', status='skeleton')
        self.add('3.1', 'bridge', stage='split')
        with self.repo.connect() as db:
            self.repo.update_unit(outer, db=db, core_idea='Use the auxiliary lemma.')
        payloads = {}

        def claim(role, payload, *args):
            self.assertEqual(role, 'claim')
            payloads[payload['statement']] = payload
            return UNKNOWN, 'fixture', {}

        self.assertEqual(claim_sweep.candidates(self.run_dir, 5, established=True), [(outer, 5)])
        with patch.object(model_client, 'call', side_effect=claim):
            decisions = claim_sweep.execute('test', parallel=2, established=True)
        self.assertEqual([(row['unit'], row['exclusive_lines'], row['mode']) for row in decisions],
                         [(outer, 5, 'established'), (wrap, 4, 'established')])
        self.assertEqual(payloads['Demo.outer holds.'], dict(statement='Demo.outer holds.',
                         precise_statement='The proposition True holds.', core_idea='Use the auxiliary lemma.',
                         lean_signature='theorem outer : True :=', module_path='Fixture',
                         parent_statement='The Riemann Hypothesis holds.', parent_role='Supplies a premise.',
                         exclusive_lines=5, children=['Demo.wrap holds.']))
        self.assertEqual(self.repo.unit(passed)['status'], 'passed')
        self.assertEqual(self.repo.unit(old)['status'], 'skeleton')

    def test_parallel_sweep_applies_larger_branch_first(self):
        outer = self.add(1, 'Demo.outer', status='skeleton')
        wrap = self.add('1.1', 'Demo.wrap', status='skeleton')
        inner = self.add('1.1.1', 'Demo.inner')
        smaller_reviewed = Event()
        assess = claim_sweep.assess

        def review_out_of_order(run, uid, *args):
            if uid == outer:
                self.assertTrue(smaller_reviewed.wait(10))
            decision = assess(run, uid, *args)
            if uid == wrap:
                smaller_reviewed.set()
            return decision

        with patch.object(claim_sweep, 'assess', side_effect=review_out_of_order), \
             patch.object(model_client, 'call', return_value=(KNOWN, 'fixture', {})):
            decisions = claim_sweep.execute('test', parallel=2, established=True)
        self.assertEqual([(row['unit'], row['status']) for row in decisions],
                         [(outer, 'claimed_known'), (wrap, 'skipped')])
        self.assertEqual(self.repo.unit(inner)['withdrawn_by'], outer)
        self.assertEqual(self.repo.unit(wrap)['status'], 'skeleton')

    def test_withdraws_only_owned_unstarted_units_and_unpark_restores_them(self):
        children = [{'name': 'Demo.wrap', 'statement': 'Wrap holds.'}]
        outer = self.add(1, 'Demo.outer', status='skeleton', stage='done', outcome='skeleton',
                         plan={'children': children})
        waiting = self.add('1.1', 'Demo.wrap')
        started = self.add('1.2', 'Demo.child', stage='arrive', scheduler_started=True)
        grandchild = self.add('1.2.1', 'bridge', stage='arrive')
        established = self.add('1.3', 'Demo.inner', status='skeleton')
        planned = self.add('1.4', 'Demo.math', stage='arrive', plan={'children': []})
        known = self.add('1.5', 'Demo.bookB', status='claimed_known')
        shared = self.add(2, 'Demo.bookA')
        other_withdrawn = self.add('1.6', 'Demo.unrelated', status='withdrawn')
        self.repo.add_edge(outer, shared)
        with self.repo.connect() as db:
            self.repo.update_unit(outer, db=db, children=children)
            self.repo.update_unit(other_withdrawn, db=db, withdrawn_by=established)
        before = self.repo.unit(outer)
        checkpoints = {path: path.read_bytes() for path in (self.run_dir / 'units').glob('*/state.json')}

        decision = self.sweep()
        self.assertEqual((decision['unit'], decision['mode'], decision['status']), (outer, 'established', 'claimed_known'))
        self.assertEqual(decision['withdrawn'], [waiting, grandchild])
        self.assertEqual(decision['kept_descendants'], {started: 'active', established: 'skeleton',
                         planned: 'active', known: 'claimed_known', other_withdrawn: 'withdrawn'})
        self.assertEqual(records(self.run_dir / 'claim_sweep.jsonl'), [decision])
        self.assertEqual(self.repo.unit(outer), before | dict(status='claimed_known', branch_claim=True,
                         known_claim=CLAIM, known_claim_reason=KNOWN['reason']))
        for uid in (waiting, grandchild):
            unit = self.repo.unit(uid)
            self.assertEqual((unit['status'], unit['withdrawn_by']), ('withdrawn', outer))
            self.assertEqual(pipeline.queue(self.run_dir, uid), [])
        self.assertEqual(set(pipeline.queue(self.run_dir, None)), {started, planned, shared})
        self.assertFalse((self.run_dir / 'units' / waiting / 'state.json').exists())

        pipeline.unpark('test', outer)
        self.assertEqual(self.repo.unit(outer), before)
        self.assertEqual(set(pipeline.queue(self.run_dir, None)), {waiting, grandchild, started, planned, shared})
        for uid in (waiting, grandchild):
            self.assertIsNone(self.repo.unit(uid)['withdrawn_by'])
        self.assertEqual(self.repo.unit(other_withdrawn)['withdrawn_by'], established)
        for path, content in checkpoints.items():
            self.assertEqual(path.read_bytes(), content)

    def test_verification_and_progress_cover_the_exclusive_branch(self):
        outer = self.add(1, 'Demo.outer', status='skeleton', stage='done', outcome='skeleton', plan={'children': []})
        wrap = self.add('1.1', 'Demo.wrap')
        self.add('1.2', 'Demo.bookA')  # Also reachable directly from the run root.
        self.add('1.3', 'Demo.child', stage='arrive', scheduler_started=True)
        self.sweep()
        self.assertEqual(known_counts(self.run_dir), (1, 3, 0, 0, 2))
        self.assertIn('withdrawn: 2 units', inspect(self.run_dir))
        self.assertIn('3 declarations parked', inspect(self.run_dir))
        verdicts = iter(('different', 'exact', 'different'))

        def verifier(role, payload, session, sandbox, lang, event, trace):
            self.assertEqual(role, 'verifier')
            event('web_search', 'Observed', cli_event='item.completed', item_type='web_search')
            return dict(verdict=next(verdicts), source=CLAIM, evidence='Reference checked.',
                        mismatch_notes=''), 'fixture', {}

        with patch.object(model_client, 'call', side_effect=verifier):
            _, results = verify_known.execute('test', 1)
            self.assertEqual(results, [(outer, 'different', 'claimed_known')])
            _, results = verify_known.execute('test', 1)
            self.assertEqual(results, [(outer, 'exact', 'known_confirmed')])
            self.assertEqual(known_counts(self.run_dir), (0, 0, 1, 2, 2))
            with self.repo.read() as db:
                names = {name for name, in db.execute('SELECT name FROM known_folds WHERE unit=?', (outer,))}
                self.assertEqual(names, {'Demo.wrap', 'Demo.inner'})
                self.assertEqual(self.repo.cited_entry('Demo.outer', db)['declaration_count'], 2)
            _, results = verify_known.execute('test', 1, outer)
            self.assertEqual(results, [(outer, 'different', 'claimed_known')])
        self.assertEqual(known_counts(self.run_dir), (1, 3, 0, 0, 2))
        self.assertEqual(self.repo.unit(wrap)['status'], 'withdrawn')

    def test_scheduler_skips_withdrawn_units_from_a_stale_queue(self):
        outer = self.add(1, 'Demo.outer', status='skeleton')
        child = self.add('1.1', 'Demo.wrap')
        outside = self.add(2, 'Demo.bookA')
        queue_ready, resume = Event(), Event()
        dispatched = []
        self.args.max_units = 1
        real_queue = pipeline.queue

        def stale_queue(run, only, *order):
            pending = real_queue(run, only, *order)
            self.assertIn(child, pending)
            queue_ready.set()
            self.assertTrue(resume.wait(10))
            return [child, outside]

        sweep_cli = """
from pathlib import Path
import sys
from unittest.mock import patch
import claim_sweep, model_client, pipeline, source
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
                                         str(source.PROJECT), 'test', '--established'],
                                        cwd=BASE / 'tests', capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f'{outer} (5 lines) claimed_known', result.stdout)
                self.assertEqual(self.repo.unit(child)['status'], 'withdrawn')
            finally:
                resume.set()
            scheduler.result(timeout=10)
        self.assertEqual(dispatched, [outside])
        self.assertFalse((self.run_dir / 'units' / child / 'state.json').exists())

    def test_branch_claim_rechecks_descendants_started_during_model_call(self):
        self.add(1, 'Demo.outer', status='skeleton')
        starting = self.add('1.1', 'Demo.wrap')
        waiting = self.add('1.2', 'Demo.inner')
        checking, started, resume = Event(), Event(), Event()
        self.args.max_units = 1

        def claim(*args):
            checking.set()
            self.assertTrue(started.wait(10))
            return KNOWN, 'fixture', {}

        def run_unit(unit):
            self.assertEqual(unit.uid, starting)
            started.set()
            self.assertTrue(resume.wait(10))

        with patch.object(model_client, 'call', side_effect=claim), \
             patch.object(pipeline.Unit, 'run_unit', run_unit), ThreadPoolExecutor() as pool:
            sweep = pool.submit(claim_sweep.execute, 'test', established=True)
            try:
                self.assertTrue(checking.wait(10))
                scheduler = pool.submit(pipeline.execute, self.args)
                decision, = sweep.result(timeout=10)
            finally:
                resume.set()
            scheduler.result(timeout=10)
        self.assertEqual(decision['withdrawn'], [waiting])
        self.assertEqual(decision['kept_descendants'], {starting: 'active'})
        self.assertEqual(self.repo.unit(starting)['status'], 'active')
        self.assertTrue(pipeline.read(self.run_dir / 'units' / starting / 'state.json')['scheduler_started'])

    def test_failed_withdrawal_rolls_back_the_whole_branch_claim(self):
        outer = self.add(1, 'Demo.outer', status='skeleton')
        first = self.add('1.1', 'Demo.wrap')
        second = self.add('1.2', 'Demo.inner')
        with self.repo.connect() as db:
            db.execute('''
                CREATE TRIGGER fail_second_withdrawal BEFORE UPDATE ON units
                WHEN NEW.id='U0.1.2' AND NEW.status='withdrawn'
                BEGIN SELECT RAISE(ABORT, 'Simulated withdrawal failure'); END
            ''')
        decision = self.sweep()
        self.assertEqual((decision['status'], decision['error']), ('error', 'Simulated withdrawal failure'))
        self.assertEqual(self.repo.unit(outer)['status'], 'skeleton')
        self.assertIsNone(self.repo.unit(outer)['known_claim'])
        for uid in (first, second):
            self.assertEqual(self.repo.unit(uid)['status'], 'active')
            self.assertIsNone(self.repo.unit(uid)['withdrawn_by'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
