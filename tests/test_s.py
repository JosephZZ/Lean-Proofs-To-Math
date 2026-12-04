"""Acceptance tests for the COVERED statistic and coverage-first queue order (V2-S)."""
import subprocess
import sys
from threading import Event
import unittest

import coverage_progress
import pipeline
from test_m import SweepFixture
import watch

# Fixture dominator tree (one line per declaration, 9 in the closure):
#   riemannHypothesis -> Demo.outer -> Demo.wrap -> Demo.inner -> Demo.child -> bridge
#                     -> Demo.math, Demo.bookA, Demo.bookB


class Coverage(SweepFixture):
    def setUp(self):
        super().setUp()
        self.done('U0', rows=[dict(name='Demo.bookB', destination='theorem_library')])

    def done(self, uid, rows=()):
        path = self.run_dir / 'units' / uid / 'state.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        pipeline.save(path, pipeline.initial_state() | dict(stage='done', plan=dict(rows=list(rows))))

    def update(self, uid, **fields):
        with self.repo.connect() as db:
            self.repo.update_unit(uid, db=db, **fields)

    def buckets(self, result):
        return {name: lines for name, (lines, _) in result['buckets'].items() if lines}

    def test_cited_buckets_include_withdrawn_descendants_and_headline(self):
        claim = self.add(1, 'Demo.outer', status='claimed_known')
        withdrawn = self.add('1.1', 'Demo.wrap', status='withdrawn')
        self.update(withdrawn, withdrawn_by=claim)
        self.add(2, 'Demo.math', status='known_confirmed')
        self.add(3, 'Demo.bookA', status='deduped')
        result = coverage_progress.compute(self.run_dir)
        self.assertEqual(result['total'], [9, 9])
        # The withdrawn unit's subtree counts with the claim that withdrew it.
        self.assertEqual(self.buckets(result), {
            'decomposed or shared': 1, 'summarized via theorem library / bookkeeping': 1,
            'cited, confirmed': 1, 'cited, unconfirmed or differing form': 5, 'deduped (covered by reference)': 1})
        self.assertEqual(result['covered'], [8, 8])
        lines = coverage_progress.report_lines(result)
        self.assertIn('COVERED 8 lines (88.9%)  8 decls (88.9%)', lines[2])
        self.assertTrue(lines[1].startswith("DONE "))
        self.assertEqual(result['units']['cited, unconfirmed or differing form'], 1)
        self.assertEqual(result['units']['withdrawn'], 1)

        # A unit withdrawn by an established unit stays in its own, uncovered bucket.
        with self.repo.connect() as db:
            db.execute("UPDATE units SET status='skeleton' WHERE id=?", (claim,))
        self.done(claim)
        result = coverage_progress.compute(self.run_dir)
        self.assertEqual(self.buckets(result)['withdrawn (not under a citation or duplicate)'], 4)
        self.assertEqual(result['covered'], [3, 3])

    def test_exclusive_pending_sizes_drive_the_queue(self):
        outer = self.add(1, 'Demo.outer')
        self.add('1.1', 'Demo.inner', status='known_confirmed')
        math = self.add(2, 'Demo.math')
        book = self.add(3, 'Demo.bookA')
        self.update(math, importance=5)
        self.update(outer, importance=2)
        # No cache yet: importance, then shallower, then position.
        self.assertEqual(pipeline.queue(self.run_dir, None, 'coverage'), [math, book, outer])
        data = coverage_progress.refresh(self.run_dir)
        self.assertTrue((self.run_dir / coverage_progress.SIZES_FILE).exists())
        # outer dominates outer and wrap; the cited inner subtree below it is excluded.
        self.assertEqual(data['sizes'], {'U0.1': [2, 2], 'U0.2': [1, 1], 'U0.3': [1, 1]})
        self.assertEqual(pipeline.queue(self.run_dir, None, 'coverage'), [outer, math, book])
        self.assertEqual(pipeline.queue(self.run_dir, None, 'importance'), [math, book, outer])
        self.assertEqual(pipeline.queue(self.run_dir, None), [math, book, outer])
        # Suspected-known units still park at the end regardless of size.
        self.update(outer, suspected_known=True)
        self.assertEqual(pipeline.queue(self.run_dir, None, 'coverage'), [math, book, outer])
        self.assertIn('COVERED 44.4% lines, 44.4% decls', '\n'.join(watch.covered_lines(self.run_dir)))

    def test_established_units_stop_a_pending_subtree(self):
        outer = self.add(1, 'Demo.outer')
        wrap = self.add('1.1', 'Demo.wrap', status='skeleton')
        self.done(wrap)
        result = coverage_progress.compute(self.run_dir)
        self.assertEqual(result['sizes'][outer], [1, 1])
        self.assertEqual(self.buckets(result)['still pending under queued/paused units'],
                         sum(lines for lines, _ in result['sizes'].values()))
        self.assertNotIn(wrap, result['sizes'])

    def test_refresher_thread_and_cli_flag(self):
        self.add(1, 'Demo.outer')
        stop = Event()
        thread = coverage_progress.refresher(self.run_dir, stop, interval=3600)
        stop.set()
        thread.join(30)
        self.assertFalse(thread.is_alive())
        self.assertEqual(coverage_progress.read_sizes(self.run_dir)['sizes']['U0.1'], [5, 5])
        (self.run_dir / coverage_progress.SIZES_FILE).write_text('not json')
        self.assertIsNone(coverage_progress.read_sizes(self.run_dir))
        help_text = subprocess.run([sys.executable, '-B', pipeline.__file__, '--help'],
                                   capture_output=True, text=True).stdout
        self.assertIn('--queue-order {coverage,importance}', help_text)


if __name__ == '__main__':
    unittest.main()
