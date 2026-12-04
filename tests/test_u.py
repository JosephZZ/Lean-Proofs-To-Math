"""Acceptance tests for stopping work under cited branches (V2-U)."""
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Event
import unittest
from unittest.mock import patch

import pipeline
import restructure
import store
from test_m import SweepFixture
from watch import records
import withdraw_cited

MISMATCH = ('The source assumes a split reductive group. The target adds an explicit level bound, '
            'which is a special case.')


class WithdrawCited(SweepFixture):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(restructure, 'BASE', pipeline.BASE))
        self.args.max_units = None

    def cite(self, uid, mismatch=MISMATCH, reason='Known from the literature.'):
        with self.repo.connect() as db:
            db.execute('''UPDATE units SET status='claimed_known', record=json_set(record,
                '$.known_claim_reason', ?, '$.branch_claim', json('true'), '$.known_verification', json(?))
                WHERE id=?''', (reason, json.dumps(dict(verdict='special_case_of_source', mismatch_notes=mismatch)),
                                uid))

    def tree(self):
        """U0.1 cited; below it a started, a paused and a waiting unit, one inside a section,
        an established unit, and a nested cited unit with its own waiting child."""
        units = dict(
            cited=self.add(1, 'Demo.outer', status='skeleton'),
            started=self.add('1.1', 'Demo.wrap', stage='split', scheduler_started=True, serial=4),
            paused=self.add('1.2', 'Demo.child', stage='paused', scheduler_started=True, resume_stage='prover'),
            waiting=self.add('1.3', 'bridge'),
            established=self.add('1.4', 'Demo.inner', status='skeleton', stage='done', outcome='skeleton'),
            nested=self.add('1.5', 'Demo.math', status='skeleton'),
            nested_child=self.add('1.5.1', 'Demo.bookA'),
            outside=self.add(2, 'Demo.bookB', stage='split', scheduler_started=True))
        with self.repo.connect() as db:
            db.execute('INSERT INTO units VALUES (?,?,?,?)', ('U0.1.s1', 'U0.1', 'skeleton', json.dumps(
                store.FIELDS | dict(kind=store.SECTION, theorems=[], statement='A section.'))))
            db.execute("UPDATE units SET parent='U0.1.s1' WHERE id=?", (units['waiting'],))
        self.cite(units['cited'])
        self.cite(units['nested'], mismatch='无')
        return units

    def state(self, uid, name='state.json'):
        return pipeline.read(self.run_dir / 'units' / uid / name)

    def snapshot(self):
        with self.repo.read() as db:
            tables = {table: db.execute(f'SELECT * FROM {table} ORDER BY 1,2').fetchall()
                      for table in ('units', 'edges', 'unit_names', 'provisional_folds')}
        files = {str(path): path.read_bytes() for path in (self.run_dir / 'units').glob('*/state*.json')}
        return tables, files

    def by_cited(self, results):
        return {row['cited']: row for row in results}

    def test_started_descendants_are_withdrawn_and_never_resumed(self):
        u = self.tree()
        before = self.snapshot()
        dry = self.by_cited(withdraw_cited.apply('test', dry_run=True))
        self.assertEqual(self.snapshot(), before)
        self.assertFalse((self.run_dir / withdraw_cited.JOURNAL).exists())
        started_state = self.state(u['started'])

        results = self.by_cited(withdraw_cited.apply('test'))
        self.assertEqual(results, dry | {k: v for k, v in results.items() if k not in dry})
        outer = results[u['cited']]
        self.assertEqual([(w['unit'], w['started'], w['stage']) for w in outer['withdrawn']],
                         [(u['started'], True, 'split'), (u['paused'], True, 'paused'), (u['waiting'], False, None)])
        self.assertEqual(outer['kept'], {u['established']: 'skeleton', u['nested']: 'claimed_known'})
        self.assertEqual([w['unit'] for w in results[u['nested']]['withdrawn']], [u['nested_child']])
        for key, owner in (('started', 'cited'), ('paused', 'cited'), ('waiting', 'cited'),
                           ('nested_child', 'nested')):
            unit = self.repo.unit(u[key])
            self.assertEqual((unit['status'], unit['withdrawn_by'], unit['withdrawn_reason']),
                             ('withdrawn', u[owner], 'cited branch'))
        # Terminal checkpoints for started units, with the old state kept beside them.
        self.assertEqual(self.state(u['started'])['stage'], 'withdrawn')
        self.assertEqual(self.state(u['started'])['withdrawn_prev_stage'], 'split')
        self.assertEqual(self.state(u['started'], pipeline.WITHDRAWN_PREV), started_state)
        self.assertEqual(self.state(u['paused'])['stage'], 'withdrawn')
        self.assertFalse((self.run_dir / 'units' / u['waiting'] / 'state.json').exists())
        # The literature difference is a note on the cited unit.
        note = self.repo.unit(u['cited'])['literature_difference']
        self.assertEqual((note['label'], note['verdict'], note['source']),
                         ('difference from the literature', 'special_case_of_source',
                          'known_verification.mismatch_notes'))
        self.assertIn('explicit level bound', note['text'])
        self.assertEqual(self.repo.unit(u['nested'])['literature_difference']['text'],
                         'The verifier recorded no difference.')
        failed = dict(known_claim_reason='Holds once the normalization is checked.',
                      known_verification=dict(verdict='unverifiable', mismatch_notes='Verifier attempt failed: JSON'))
        self.assertEqual(withdraw_cited.literature_difference(failed)['source'], 'known_claim_reason')
        failed['known_verification_history'] = [dict(verdict='different', mismatch_notes='Other normalization.')]
        self.assertEqual(withdraw_cited.literature_difference(failed)['text'], 'Other normalization.')
        # Never queued, dispatched or resumed.
        self.assertEqual(pipeline.queue(self.run_dir, None), [u['outside']])
        for key in ('started', 'paused', 'waiting'):
            self.assertIsNone(pipeline.start_unit(self.run_dir, u[key], self.args, {}, None, None))
        self.args.resume_paused, self.args.max_units = True, 0
        pipeline.execute(self.args)
        self.assertEqual(self.state(u['paused'])['stage'], 'withdrawn')
        with self.repo.read() as db:
            drafts = list(self.repo.draft_children(db))
        self.assertNotIn(u['started'], {owner for owner, _ in drafts})
        # Idempotent: a second apply changes nothing and journals nothing.
        journal = (self.run_dir / withdraw_cited.JOURNAL).read_text()
        after = self.snapshot()
        again = self.by_cited(withdraw_cited.apply('test'))
        self.assertEqual(again[u['cited']]['withdrawn'], [])
        self.assertEqual(self.snapshot(), after)
        self.assertEqual((self.run_dir / withdraw_cited.JOURNAL).read_text(), journal)

    def test_established_and_other_descendants_are_untouched(self):
        u = self.tree()
        with self.repo.connect() as db:
            db.execute("UPDATE units SET status='deduped' WHERE id=?", (u['waiting'],))
        with self.repo.read() as db:
            rows = {key: db.execute('SELECT * FROM units WHERE id=?', (u[key],)).fetchone()
                    for key in ('established', 'waiting', 'outside')}
        established_state = (self.run_dir / 'units' / u['established'] / 'state.json').read_bytes()
        outside_state = (self.run_dir / 'units' / u['outside'] / 'state.json').read_bytes()
        results = self.by_cited(withdraw_cited.apply('test'))
        self.assertEqual(results[u['cited']]['kept'], {u['waiting']: 'deduped', u['established']: 'skeleton',
                                                       u['nested']: 'claimed_known'})
        with self.repo.read() as db:
            self.assertEqual({key: db.execute('SELECT * FROM units WHERE id=?', (u[key],)).fetchone()
                              for key in rows}, rows)
        self.assertEqual((self.run_dir / 'units' / u['established'] / 'state.json').read_bytes(), established_state)
        self.assertEqual((self.run_dir / 'units' / u['outside'] / 'state.json').read_bytes(), outside_state)

    def test_a_running_worker_does_not_overwrite_the_withdrawal(self):
        u = self.tree()
        worker = pipeline.Unit(self.run_dir, u['started'], self.args, {}, None)
        calls = []

        def step():
            # The model call is in flight when the branch is withdrawn; its checkpoint must not land.
            calls.append(worker.state['stage'])
            withdraw_cited.apply('test')
            worker.checkpoint('coverage', candidate=dict(children=[]))

        with patch.object(worker, 'step', side_effect=step):
            worker.run_unit()  # stops cleanly
        self.assertEqual(calls, ['split'])
        state = self.state(u['started'])
        self.assertEqual((state['stage'], 'candidate' in state), ('withdrawn', False))
        self.assertEqual(records(worker.directory / 'events.jsonl')[-1]['action'], 'withdrawn')
        # Close and a self-claim also refuse a withdrawn unit.
        with self.assertRaises(store.UnitWithdrawn):
            pipeline.pin.close_parent(u['started'], 'skeleton')
        with self.assertRaises(store.UnitWithdrawn), pipeline.dispatch_lock(self.run_dir), self.repo.connect() as db:
            pipeline.park_known(self.run_dir, u['started'], state, {}, 'reason', db)
        with self.assertRaises(store.UnitWithdrawn):
            worker.close()

        # A checkpoint racing the withdrawal waits on the dispatch lock and then sees it.
        racer = pipeline.Unit(self.run_dir, u['outside'], self.args, {}, None)
        holding, release = Event(), Event()

        def withdraw_while_locked():
            with pipeline.dispatch_lock(self.run_dir):
                holding.set()
                self.assertTrue(release.wait(10))
                with self.repo.connect() as db:
                    db.execute("UPDATE units SET status='withdrawn' WHERE id=?", (u['outside'],))
                pipeline.save(racer.path, racer.state | dict(stage='withdrawn'))

        with ThreadPoolExecutor() as pool:
            withdrawing = pool.submit(withdraw_while_locked)
            self.assertTrue(holding.wait(10))
            checkpoint = pool.submit(racer.checkpoint, 'coverage', candidate={})
            release.set()
            withdrawing.result(timeout=10)
            with self.assertRaises(store.UnitWithdrawn):
                checkpoint.result(timeout=10)
        self.assertEqual(self.state(u['outside'])['stage'], 'withdrawn')

    def test_revert_restores_exactly(self):
        u = self.tree()
        with self.repo.connect() as db:
            db.execute('INSERT INTO provisional_folds VALUES (?,?,?)', (u['started'], 'Demo.math', 'shell'))
        before = self.snapshot()
        withdraw_cited.apply('test')
        # A worker without the V2-U re-check overwrote one terminal checkpoint; a re-apply resyncs it.
        stale = self.run_dir / 'units' / u['paused'] / 'state.json'
        pipeline.save(stale, self.state(u['paused'], pipeline.WITHDRAWN_PREV) | dict(stage='prover'))
        resynced = self.by_cited(withdraw_cited.apply('test'))[u['cited']]['resynced']
        self.assertEqual(resynced, [u['paused']])
        self.assertEqual(self.state(u['paused'])['stage'], 'withdrawn')
        self.assertNotEqual(self.snapshot(), before)
        reverted = withdraw_cited.revert('test')
        self.assertEqual(len(reverted), 3)
        self.assertEqual(self.snapshot(), before)
        rows = records(self.run_dir / withdraw_cited.JOURNAL)
        self.assertEqual(sum('revert' in row for row in rows), sum('revert' not in row for row in rows))
        with self.assertRaisesRegex(ValueError, 'No applied withdrawal'):
            withdraw_cited.revert('test')
        # The reverted units are queued again.
        self.assertEqual(set(pipeline.queue(self.run_dir, None)),
                         {u['started'], u['waiting'], u['nested_child'], u['outside']})

    def test_unpark_returns_withdrawn_descendants_with_their_checkpoints(self):
        u = self.tree()
        started_state = self.state(u['started'])
        withdraw_cited.apply('test')
        pipeline.unpark('test', u['cited'])
        unit = self.repo.unit(u['started'])
        self.assertEqual((unit['status'], unit['withdrawn_by'], unit['withdrawn_reason']), ('active', None, None))
        self.assertEqual(self.state(u['started']), started_state)
        self.assertFalse((self.run_dir / 'units' / u['started'] / pipeline.WITHDRAWN_PREV).exists())
        self.assertEqual(self.repo.unit(u['nested_child'])['status'], 'withdrawn')


if __name__ == '__main__':
    unittest.main()
