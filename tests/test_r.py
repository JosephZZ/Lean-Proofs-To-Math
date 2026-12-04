"""Acceptance tests for applying restructure audits to a live run (V2-R)."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

import claim_sweep
import coverage
import dependency_stats
import obs
import pipeline
import restructure
from test_m import SweepFixture
from watch import inspect, records


def plan(operations, new_children=(), mapping=()):
    return dict(verdict='restructure', summary='', operations=[
        dict(op=op, units=list(units), new_statement=statement, reason=reason)
        for op, units, statement, reason in operations],
        new_children=list(new_children), mapping=list(mapping), deepest_level_affected=1)


class Restructure(SweepFixture):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(restructure, 'BASE', pipeline.BASE))
        self.plans = Path(self.enterContext(tempfile.TemporaryDirectory(dir=pipeline.BASE)))

    def write(self, target, data):
        cli = dict(type='result', result='Here is the plan:\n```json\n' + json.dumps(data) + '\n```')
        (self.plans / f'{target}.raw.json').write_text(json.dumps(cli) + '\nstderr tail\n')

    def phase(self, number, dry_run=False):
        outcome = restructure.execute_phase('test', self.plans, number, dry_run)
        return {row['action']['id']: (row['outcome'], row['detail']) for row in outcome['results']}, outcome

    def snapshot(self):
        with self.repo.read() as db:
            tables = {table: db.execute(f'SELECT * FROM {table} ORDER BY 1,2').fetchall()
                      for table in ('units', 'edges', 'unit_names', 'provisional_folds', 'known_folds')}
        states = {str(path): path.read_bytes() for path in (self.run_dir / 'units').glob('*/state.json')}
        return tables, states

    def done(self, suffix, name, **fields):
        return self.add(suffix, name, status='skeleton', stage='done', outcome='skeleton', **fields)

    # ------------------------------------------------------------- phase 1

    def test_cite_withdraws_only_unstarted_descendants_and_defers_live_units(self):
        outer = self.done(1, 'Demo.outer')
        waiting = self.add('1.1', 'Demo.wrap')
        started = self.add('1.2', 'Demo.child', stage='arrive', scheduler_started=True)
        below_started = self.add('1.2.1', 'bridge', stage='arrive')
        established = self.add('1.3', 'Demo.inner', status='skeleton')
        live = self.add(2, 'Demo.math', stage='split', scheduler_started=True)
        queued = self.add(3, 'Demo.bookA')
        known = self.add(4, 'Demo.bookB', status='claimed_known')
        reason = 'Classical. Source: A. Writer, Sample Results, Invent. Math. 1 (2001).'
        self.write('U0', plan([('cite_known', [outer], '', reason), ('cite_known', [live], '', reason),
                               ('cite_known', [queued], '', reason), ('cite_known', [known], '', reason),
                               ('cite_known', ['NEW-1'], '', reason)]))
        before = self.snapshot()
        results, _ = self.phase(1, dry_run=True)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(results[f'U0#1:{outer}'][0], 'would_apply')

        results, outcome = self.phase(1)
        self.assertEqual(results[f'U0#1:{outer}'][1]['withdrawn'], [waiting, below_started])
        self.assertEqual(results[f'U0#1:{outer}'][1]['kept_descendants'],
                         {started: 'active', established: 'skeleton'})
        self.assertEqual(results[f'U0#2:{live}'][0], 'deferred')
        self.assertEqual(results[f'U0#3:{queued}'][1]['mode'], 'queue')
        self.assertEqual(results[f'U0#4:{known}'], ('skipped', 'already claimed_known'))
        self.assertEqual([note['unit'] for note in outcome['notes']], ['NEW-1'])
        unit = self.repo.unit(outer)
        self.assertEqual((unit['status'], unit['branch_claim']), ('claimed_known', True))
        self.assertEqual(unit['known_claim']['source'], 'restructure_audit')
        self.assertEqual(unit['known_claim']['citation'], 'A. Writer, Sample Results, Invent. Math. 1 (2001).')
        self.assertEqual(unit['known_claim_reason'], reason)
        for uid in (waiting, below_started):
            self.assertEqual((self.repo.unit(uid)['status'], self.repo.unit(uid)['withdrawn_by']), ('withdrawn', outer))
        for uid in (started, established, live):
            self.assertIsNone(self.repo.unit(uid)['withdrawn_by'])
        self.assertEqual(self.repo.unit(queued)['status'], 'claimed_known')
        self.assertFalse(self.repo.unit(queued)['branch_claim'])
        self.assertEqual(pipeline.read(self.run_dir / 'units' / queued / 'state.json')['known_claim']['kind'], 'paper')
        self.assertEqual(set(pipeline.queue(self.run_dir, None)), {started, below_started, live} - {below_started})
        # Applied actions are not repeated; the deferred one is retried once its unit is idle.
        state = pipeline.read(self.run_dir / 'units' / live / 'state.json')
        pipeline.save(self.run_dir / 'units' / live / 'state.json', state | dict(stage='paused'))
        results, _ = self.phase(1)
        self.assertEqual(results[f'U0#1:{outer}'][0], 'already_applied')
        self.assertEqual(results[f'U0#2:{live}'][0], 'applied')
        pipeline.unpark('test', outer)
        self.assertEqual(self.repo.unit(outer)['status'], 'skeleton')
        self.assertEqual({self.repo.unit(uid)['status'] for uid in (waiting, below_started)}, {'active'})

    def test_dedupe_is_never_queued_counts_as_covered_and_unpark_restores_it(self):
        duplicate = self.done(1, 'Demo.outer')
        waiting = self.add('1.1', 'Demo.wrap')
        live = self.add('1.2', 'Demo.child', stage='split', scheduler_started=True)
        proven = self.done(2, 'Demo.bookA')
        single = self.add(3, 'Demo.inner')
        self.write('U0', plan([('dedupe', [duplicate, proven], '', 'Same theorem.'),
                               ('dedupe', [single, waiting, proven], '', 'Both repeat it.')]))
        results, _ = self.phase(1)
        self.assertEqual(results[f'U0#1:{duplicate}'][1]['withdrawn'], [waiting])
        self.assertEqual(results[f'U0#1:{duplicate}'][1]['kept_descendants'], {live: 'active'})
        self.assertEqual(results[f'U0#2:{waiting}'], ('skipped', 'already withdrawn'))
        for uid in (duplicate, single):
            unit = self.repo.unit(uid)
            self.assertEqual((unit['status'], unit['duplicate_of']), ('deduped', proven))
            self.assertEqual(unit['restructure']['reason'], 'Same theorem.' if uid == duplicate else 'Both repeat it.')
        self.assertEqual(self.repo.unit(waiting)['withdrawn_by'], duplicate)
        self.assertNotIn(single, pipeline.queue(self.run_dir, None))
        with self.repo.read() as db:
            markers = self.repo.binding_markers(db)
            self.assertEqual(markers['Demo.outer'], f'[unit {duplicate} deduped: covered by reference to {proven}]')
            self.assertEqual(dependency_stats.restructure_progress(db), (2, 0, 0))
        screen = inspect(self.run_dir)
        self.assertIn('deduped (covered by reference): 2 units', screen)
        self.assertIn(f'{single:12} deduped → {proven}', screen)
        pipeline.unpark('test', single)
        self.assertEqual(self.repo.unit(single)['status'], 'active')
        self.assertIn(single, pipeline.queue(self.run_dir, None))
        pipeline.unpark('test', duplicate)
        self.assertEqual((self.repo.unit(duplicate)['status'], self.repo.unit(duplicate)['duplicate_of']),
                         ('skeleton', None))
        self.assertEqual(self.repo.unit(waiting)['status'], 'active')

    def test_verdict_cleanup_removes_only_quota_failures(self):
        uid = self.add(1, 'Demo.outer', status='claimed_known')
        entry = dict(verdict='unverifiable', source={}, evidence='Verifier attempt failed: CLI exited 1',
                     mismatch_notes='')
        history = [entry | dict(time='2026-11-25T11:00:00+00:00', web_search_events=[]),
                   entry | dict(time='2026-11-25T12:20:00+00:00', web_search_events=['item.completed:web_search']),
                   entry | dict(time='2026-11-25T12:23:00+00:00', web_search_events=[], verdict='different'),
                   entry | dict(time='2026-11-25T12:36:00+00:00', web_search_events=[])]
        with self.repo.connect() as db:
            self.repo.update_unit(uid, db=db, known_verification=history[-1], known_verification_history=history)
        removed = restructure.clean_verdicts('test')
        self.assertEqual([(row['unit'], row['time']) for row in removed], [(uid, history[-1]['time'])])
        unit = self.repo.unit(uid)
        self.assertEqual(unit['known_verification_history'], history[:3])
        self.assertEqual(unit['known_verification'], history[2])
        restructure.revert('test', 'verdict-cleanup')
        self.assertEqual(self.repo.unit(uid)['known_verification_history'], history)

    def test_verifier_records_claude_web_search_events(self):
        import verify_known
        uid = self.add(1, 'Demo.outer', status='claimed_known')
        attempt = verify_known.Verification(self.run_dir, self.repo.unit(uid), 'en', {})
        attempt.model_event('web_search', 'Claude web tool', query='reference')  # The Claude CLI gives no item fields.
        attempt.model_event('web_search', 'Codex reported web search', cli_event='item.completed', item_type='web_search')
        self.assertEqual(attempt.web_search_events, {'tool_use:web_search', 'item.completed:web_search'})

    # ------------------------------------------------------------- phase 2

    def test_section_nodes_are_transparent_to_queue_lean_coverage_and_observation(self):
        parent = self.done(1, 'Demo.outer', )
        first = self.done('1.1', 'Demo.wrap')
        second = self.add('1.2', 'Demo.inner')
        third = self.add('1.3', 'Demo.child')
        with self.repo.connect() as db:
            self.repo.update_unit(first, db=db, coverage=[dict(name='Demo.math', destination='shell')])
            edges = db.execute('SELECT * FROM edges ORDER BY 1,2').fetchall()
        self.write('U0.1', plan([('group', [first, second], 'Wrap and inner hold together.', 'One section.')],
                                [dict(id='NEW-1', statement='Wrap and inner.', contains=[first, second])]))
        results, _ = self.phase(2)
        section = results['U0.1#1'][1]['section']
        self.assertEqual(section, 'U0.1.s1')
        unit = self.repo.unit(section)
        self.assertEqual((unit['kind'], unit['status'], unit['theorems'], unit['parent']),
                         ('section', 'skeleton', [], parent))
        self.assertEqual(unit['statement'], 'Wrap and inner hold together.')
        self.assertEqual(unit['restructure']['reason'], 'One section.')
        with self.repo.read() as db:
            self.assertFalse(db.execute('SELECT 1 FROM unit_names WHERE unit=?', (section,)).fetchone())
            self.assertEqual(db.execute('SELECT * FROM edges ORDER BY 1,2').fetchall(), edges)
            self.assertEqual(self.repo.real_parent(first, db), parent)
            self.assertEqual(self.repo.unit_children(parent, db), [third, first, second])
            self.assertEqual(self.repo.nav_folds(db), {'Demo.math': ('shell', False)})
            self.assertEqual(dependency_stats.restructure_progress(db), (0, 0, 1))
        self.assertEqual(self.repo.unit(first)['parent'], section)
        # Never queued, even with a checkpoint, and never dispatched.
        (self.run_dir / 'units' / section).mkdir(parents=True)
        pipeline.save(self.run_dir / 'units' / section / 'state.json', pipeline.initial_state())
        self.assertEqual(set(pipeline.queue(self.run_dir, None)), {second, third})
        self.assertIsNone(pipeline.start_unit(self.run_dir, section, self.args, {}, None, None))
        (self.run_dir / 'units' / section / 'state.json').unlink()
        # The established-branch sweep and claim payloads look through the section.
        self.assertEqual([uid for uid, _ in claim_sweep.candidates(self.run_dir, 0, established=True)], [parent])
        observed = obs.observation(second, role=None)
        self.assertEqual({row['id'] for row in observed['rows']['8']['siblings']}, {first, third})
        self.assertEqual([row.get('kind') for row in observed['rows']['8']['ancestors']], [None, None, 'section'])
        self.assertEqual(observed['rows']['8']['other_users'], [])
        with patch.object(coverage.Store, 'established_bindings', wraps=self.repo.established_bindings):
            self.assertIsInstance(coverage.duplicate_notes(pipeline.nav.open_map().__enter__(), {}, 0), list)

    def test_merge_reparents_children_and_withdraws_unstarted_sources(self):
        parent = self.done(1, 'Demo.outer')
        merged = self.done('1.1', 'Demo.wrap')
        kept = self.add('1.1.1', 'Demo.inner')
        established = self.done('1.1.2', 'Demo.child')
        waiting = self.add('1.2', 'bridge')
        busy = self.done('1.3', 'Demo.bookA')
        live_child = self.add('1.3.1', 'Demo.math', stage='coverage', scheduler_started=True)
        with self.repo.connect() as db:
            self.repo.update_unit(merged, db=db, coverage=[dict(name='Demo.bookB', destination='bookkeeping')])
            edges = db.execute('SELECT * FROM edges ORDER BY 1,2').fetchall()
        mapping = [dict(unit=uid, fate='merged') for uid in (merged, waiting, busy)]
        self.write('U0.1', plan([('merge', [merged], '', 'Assembly step.'), ('flatten', [waiting], '', 'Not new.'),
                                 ('merge', [busy, parent], '', 'Bookkeeping.')], mapping=mapping))
        results, _ = self.phase(2)
        self.assertEqual(results[f'U0.1#1:{merged}'][1]['reparented'], [kept, established])
        self.assertEqual(results[f'U0.1#2:{waiting}'][1]['mode'], 'withdrawn')
        self.assertEqual(results[f'U0.1#3:{busy}'][0], 'deferred')
        unit = self.repo.unit(merged)
        self.assertEqual((unit['status'], unit['merged_into']), ('merged', parent))
        self.assertEqual({self.repo.unit(uid)['parent'] for uid in (kept, established)}, {parent})
        self.assertEqual(self.repo.unit(kept)['status'], 'active')
        self.assertEqual(self.repo.unit(busy)['status'], 'skeleton')
        unit = self.repo.unit(waiting)
        self.assertEqual((unit['status'], unit['withdrawn_by'], unit['merged_into']), ('withdrawn', parent, parent))
        with self.repo.read() as db:
            self.assertEqual(db.execute('SELECT * FROM edges ORDER BY 1,2').fetchall(), edges)
            self.assertEqual(self.repo.nav_folds(db)['Demo.bookB'], ('bookkeeping', False))
            self.assertEqual(self.repo.lean_parent(kept, db), merged)
        self.assertEqual(pipeline.merged_layer(parent), {'Demo.wrap', 'Demo.inner', 'Demo.child'})
        self.assertIn(kept, pipeline.queue(self.run_dir, None))
        self.assertNotIn(waiting, pipeline.queue(self.run_dir, None))
        self.assertIn(f'{merged:12} merged into {parent}', inspect(self.run_dir))

    def test_merge_into_a_new_section_and_grouping_across_levels(self):
        parent = self.done(1, 'Demo.outer')
        first = self.done('1.1', 'Demo.wrap')
        absorbed = self.done('1.2', 'Demo.inner')
        tool = self.add('1.2.1', 'Demo.child')
        self.write('U0.1', plan([('group', [first, tool], 'Joint statement.', 'One section.'),
                                 ('merge', [absorbed, 'NEW-1'], '', 'Combination step of NEW-1.')],
                                [dict(id='NEW-1', statement='Joint.', contains=[first, absorbed, tool])]))
        results, _ = self.phase(2)
        section = results['U0.1#1'][1]['section']
        self.assertEqual(results[f'U0.1#2:{absorbed}'][1],
                         dict(mode='merged', merged_into=parent, children_to=section, reparented=[tool]))
        self.assertEqual({self.repo.unit(uid)['parent'] for uid in (first, tool)}, {section})
        with self.repo.read() as db:
            self.assertEqual(self.repo.real_parent(tool, db), parent)

    # ------------------------------------------------------------- journal

    def test_revert_restores_exactly(self):
        outer = self.done(1, 'Demo.outer')
        self.add('1.1', 'Demo.wrap')
        merged = self.done('1.2', 'Demo.inner')
        self.add('1.2.1', 'Demo.child')
        self.add('1.3', 'bridge')
        queued = self.add(2, 'Demo.bookA', stage='paused', scheduler_started=True, resume_stage='split')
        with self.repo.connect() as db:
            db.execute("INSERT INTO provisional_folds VALUES (?,?,?)", (queued, 'Demo.math', 'shell'))
        self.write('U0', plan([('cite_known', [queued], '', 'Source: Book on things.')]))
        self.write('U0.1', plan([('merge', [merged], '', 'Step.'), ('group', ['U0.1.1', 'U0.1.3'], 'Both.', 'One.'),
                                 ('dedupe', ['U0.1.3', 'U0.1.1'], '', 'Same.')],
                                mapping=[dict(unit=merged, fate='merged')]))
        before = self.snapshot()
        self.phase(1)
        self.phase(2)
        after = self.snapshot()
        self.assertNotEqual(after, before)
        self.assertEqual(self.repo.unit(queued)['status'], 'claimed_known')
        reverted = restructure.revert('test', 'U0.1#1')
        self.assertEqual([action for action, _ in reverted], [f'U0.1#1:{merged}'])
        self.assertEqual(self.repo.unit(merged)['status'], 'skeleton')
        self.assertEqual(self.repo.unit('U0.1.2.1')['parent'], merged)
        restructure.revert('test')
        self.assertEqual(self.snapshot(), before)
        rows = records(self.run_dir / restructure.JOURNAL)
        self.assertEqual(len([row for row in rows if 'revert' in row]), len([row for row in rows if 'revert' not in row]))
        with self.assertRaisesRegex(ValueError, 'No applied restructure action'):
            restructure.revert('test')

    def test_interpretation_prefers_the_closer_audit_and_reports_conflicts(self):
        self.write('U0', plan([('cite_known', ['U0.1'], '', 'Known.'), ('cite_known', ['U0.2'], '', 'Known.'),
                               ('group', ['U0.1.1', 'U0.1.2'], 'Outer view.', 'Group.'),
                               ('merge', ['U0.2.1', 'U0.2.2'], '', 'Fold.')],
                              mapping=[dict(unit='U0.2.1', fate='merged')]))
        self.write('U0.1', plan([('cite_known', ['U0.1'], '', 'Known here too.'),
                                 ('group', ['U0.1.2', 'U0.1.3'], 'Inner view.', 'Group.')]))
        self.write('U0.2', plan([('merge', ['U0.2.1', 'U0.2.2'], '', 'Fold.')],
                                mapping=[dict(unit='U0.2.1', fate='merged')]))
        actions, conflicts, duplicates, restates, notes = restructure.resolve(restructure.load_plans(self.plans))
        ids = {action['id'] for action in actions if not action.get('member_of')}
        self.assertEqual(ids, {'U0.1#1:U0.1', 'U0.1#2', 'U0.2#1:U0.2.1'})
        self.assertEqual({(row['op_id'], row['unit'], row['winner']) for row in conflicts},
                         {('U0#2', 'U0.2', 'U0.2'), ('U0#3', 'U0.1.2', 'U0.1')})
        self.assertEqual({(row['op_id'], row['unit']) for row in duplicates},
                         {('U0#1', 'U0.1'), ('U0#4', 'U0.2.1')})

    # ------------------------------------------------------------- concurrency

    def test_scheduler_dispatch_and_restructure_serialize_on_the_dispatch_lock(self):
        outer = self.done(1, 'Demo.outer')
        racing = self.add('1.1', 'Demo.wrap')
        quiet = self.add('1.2', 'Demo.inner')
        duplicate = self.add(2, 'Demo.bookA')
        self.write('U0', plan([('cite_known', [outer], '', 'Known.'),
                               ('dedupe', [duplicate, outer], '', 'Same.')]))
        holding, release = Event(), Event()

        def scheduler_dispatch():
            # The scheduler marks a unit started while it holds the dispatch lock.
            with pipeline.dispatch_lock(self.run_dir):
                holding.set()
                self.assertTrue(release.wait(10))
                path = self.run_dir / 'units' / racing / 'state.json'
                path.parent.mkdir(parents=True, exist_ok=True)
                pipeline.save(path, pipeline.initial_state() | dict(scheduler_started=True))

        with ThreadPoolExecutor() as pool:
            dispatcher = pool.submit(scheduler_dispatch)
            self.assertTrue(holding.wait(10))
            applying = pool.submit(self.phase, 1)
            release.set()
            dispatcher.result(timeout=10)
            results, _ = applying.result(timeout=30)
        self.assertEqual(results[f'U0#1:{outer}'][1]['withdrawn'], [quiet])
        self.assertEqual(results[f'U0#1:{outer}'][1]['kept_descendants'], {racing: 'active'})
        self.assertEqual(self.repo.unit(racing)['status'], 'active')
        # A stale queue entry for a unit deduped in the meantime is rejected at dispatch.
        self.assertEqual(self.repo.unit(duplicate)['status'], 'deduped')
        self.assertIsNone(pipeline.start_unit(self.run_dir, duplicate, self.args, {}, None, None))
        self.assertFalse((self.run_dir / 'units' / duplicate / 'state.json').exists())

    def test_failed_action_rolls_back_and_writes_no_journal(self):
        outer = self.done(1, 'Demo.outer')
        child = self.add('1.1', 'Demo.wrap')
        with self.repo.connect() as db:
            db.execute('''CREATE TRIGGER fail BEFORE UPDATE ON units WHEN NEW.id='U0.1' AND NEW.status='claimed_known'
                          BEGIN SELECT RAISE(ABORT, 'Simulated failure'); END''')
        self.write('U0', plan([('cite_known', [outer], '', 'Known.')]))
        before = self.snapshot()
        results, _ = self.phase(1)
        self.assertEqual(results[f'U0#1:{outer}'], ('error', 'Simulated failure'))
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.repo.unit(child)['status'], 'active')
        self.assertEqual(records(self.run_dir / restructure.JOURNAL), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
