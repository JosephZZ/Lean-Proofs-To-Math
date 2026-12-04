"""Acceptance tests for global importance recalibration and leaf mode (V2-T)."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import model_client
import pipeline
import recalibrate
from test_b import split
from test_m import SweepFixture


def child(name, importance=3):
    return dict(name=name, importance=importance, role='Supplies a premise.',
                statement='True holds.', precise_statement='The proposition True holds.')


class Fixture(SweepFixture):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(recalibrate, 'BASE', pipeline.BASE))
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory(dir=pipeline.BASE)))

    def unit(self, uid, status='active', importance=3, ascii=True, theorem=None, **fields):
        record = dict(importance=importance, statement=f'Statement of {uid} — ζ.', parent_role='Premise.') | fields
        with self.repo.connect() as db:
            self.repo._insert_unit(db, uid, [theorem or f'X.{uid}'], status, record)
            if not ascii:  # a record stored in another JSON format must also revert byte-exactly
                text, = db.execute('SELECT record FROM units WHERE id=?', (uid,)).fetchone()
                db.execute('UPDATE units SET record=? WHERE id=?',
                           (json.dumps(json.loads(text), ensure_ascii=False), uid))
        return uid

    def tree(self):
        # U0 → U0.1 (level 1) → U0.1.1 (level 2, anchor) → U0.1.1.1 (skeleton) → two active leaves
        self.unit('U0.1', 'skeleton', 4)
        self.unit('U0.1.1', 'skeleton', 4)
        self.unit('U0.1.1.1', 'skeleton', 4, ascii=False)
        self.unit('U0.1.1.1.1', 'active', 4)
        self.unit('U0.1.1.1.2', 'active', 3, ascii=False)
        self.unit('U0.1.1.2', 'claimed_known', 4)
        self.unit('U0.1.1.3', 'active', 3)

    def snapshot(self):
        with self.repo.read() as db:
            return db.execute('SELECT * FROM units ORDER BY id').fetchall()

    def importance(self, uid):
        return self.repo.unit(uid)['importance']


class Recalibrate(Fixture):
    def scores(self, **values):
        return {uid.replace('_', '.'): dict(model=value, reason='r', batch='b') for uid, value in values.items()}

    def test_targets_anchors_and_child_not_above_parent(self):
        self.tree()
        pipeline.configure(self.run_dir)
        tree = recalibrate.read_tree(self.run_dir)
        # Levels 0–2 are fixed anchors; only active/skeleton units below level 2 are scored.
        self.assertEqual(tree.targets(), ['U0.1.1.1', 'U0.1.1.1.1', 'U0.1.1.1.2', 'U0.1.1.3'])
        self.assertEqual([item['id'] for item in recalibrate.anchors(tree)], ['U0', 'U0.1', 'U0.1.1'])
        cache = self.scores(U0_1_1_1=3, U0_1_1_1_1=4, U0_1_1_1_2=1, U0_1_1_3=5)
        recalibrate.apply(self.run_dir, cache, now='T')
        # The child scored 4 is clamped to its parent's new 3; level 1 maps to 2; 5 is clamped to the
        # fixed level-2 parent's 4.
        self.assertEqual({uid: self.importance(uid) for uid in cache},
                         {'U0.1.1.1': 3, 'U0.1.1.1.1': 3, 'U0.1.1.1.2': 2, 'U0.1.1.3': 4})
        self.assertEqual(self.importance('U0.1.1.2'), 4)  # not a target
        self.assertEqual(self.importance('U0.1.1'), 4)  # anchor
        record = self.repo.unit('U0.1.1.1.1')
        self.assertEqual((record['importance_prev'], record['importance_recalibrated_at']), (4, 'T'))
        # importance_prev is stored once: a second apply keeps the original score.
        recalibrate.apply(self.run_dir, self.scores(U0_1_1_1=2, U0_1_1_1_1=2, U0_1_1_1_2=2, U0_1_1_3=2), now='T2')
        record = self.repo.unit('U0.1.1.1.1')
        self.assertEqual((record['importance'], record['importance_prev'], record['importance_recalibrated_at']),
                         (2, 4, 'T2'))
        tree = recalibrate.read_tree(self.run_dir)
        for uid, parent in tree.parent.items():
            if uid in cache and parent is not None:
                self.assertLessEqual(tree.importance(uid), tree.importance(parent))

    def test_revert_restores_exactly(self):
        self.tree()
        before = self.snapshot()
        pipeline.configure(self.run_dir)
        recalibrate.apply(self.run_dir, self.scores(U0_1_1_1=2, U0_1_1_1_1=2, U0_1_1_1_2=3, U0_1_1_3=2))
        self.assertNotEqual(self.snapshot(), before)
        self.assertEqual(recalibrate.revert(self.run_dir), 4)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(recalibrate.revert(self.run_dir), 0)

    def test_branch_batches_and_model_payload(self):
        self.tree()
        self.unit('U0.1.1.1.1.1', 'active', 3)
        pipeline.configure(self.run_dir)
        tree = recalibrate.read_tree(self.run_dir)
        needed = set(tree.targets())
        # Whole subtrees; an oversized subtree is split below its root, keeping sibling subtrees whole.
        self.assertEqual(recalibrate.pack(tree, needed), [sorted(needed, key=recalibrate.order_key)])
        self.assertEqual(recalibrate.pack(tree, needed, limit=3),
                         [['U0.1.1.1', 'U0.1.1.1.1', 'U0.1.1.1.1.1'], ['U0.1.1.1.2'], ['U0.1.1.3']])
        payloads = []

        def call(role, payload, session, cwd, lang, event, trace, *, telemetry=None, prompt_role=None):
            self.assertEqual((role, prompt_role), ('plan_review', 'recalibrate'))
            self.assertEqual(model_client.MODELS[role], 'claude-opus-5-5')
            payloads.append(payload)
            if len(payloads) == 1:  # an incomplete answer is sent back in the same session
                return dict(scores=[]), 'session', {}
            if 'format_error' in payload:
                self.assertEqual(session, 'session')
                payload = payloads[0]
            return dict(scores=[dict(id=item['id'], importance=2, reason='Lemma.')
                                for item in payload['units']]), 'session', {}

        cache = {}
        with patch.object(model_client, 'call', side_effect=call):
            calls, _ = recalibrate.score(self.run_dir, tree, cache, parallel=1, lang='en', out=self.out, limit=3)
        self.assertEqual(len(calls), 3)
        first = payloads[0]
        self.assertEqual([item['id'] for item in first['anchors']], ['U0', 'U0.1', 'U0.1.1'])
        self.assertEqual([item['id'] for item in first['ancestors']], ['U0', 'U0.1', 'U0.1.1'])
        unit = first['units'][0]
        for key in ('id', 'parent', 'depth', 'statement', 'importance', 'status', 'descendants',
                    'subtree_pending_lines'):
            self.assertIn(key, unit)
        self.assertEqual(unit['descendants'], 3)
        self.assertEqual(set(cache), needed)
        self.assertTrue((self.out / 'scores.json').is_file())


class LeafMode(Fixture):
    def run_unit(self, importance, fixture, crash_after=None):
        uid = self.unit('U0.1', 'active', importance, theorem='Demo.wrap')
        pipeline.save(self.args.mock, fixture)
        manifest = pipeline.read(self.run_dir / 'manifest.json')
        pipeline.save(self.run_dir / 'manifest.json', manifest | dict(mock_sha256=pipeline.digest(self.args.mock)))
        self.calls = []
        original = pipeline.Unit.model

        def spy(unit, role, payload):
            self.calls.append((role, payload))
            return original(unit, role, payload)

        self.args.only, self.args.max_units, self.args.crash_after = uid, None, crash_after
        self.args.accept_revisions = True
        self.enterContext(patch.object(pipeline.Unit, 'model', spy))
        return uid

    def execute(self):
        pipeline.execute(self.args)

    def plans(self):
        library = [dict(name='Demo.inner', library='theorems', text='True holds.'),
                   dict(name='Demo.bookA', library='theorems', text='True holds.')]
        with_child = split(children=[child('Demo.inner')], library=library[1:],
                           rows=[dict(name='Demo.inner', destination='child_unit', target='Demo.inner'),
                                 dict(name='Demo.bookA', destination='theorem_library')])
        leaf = split(library=library, rows=[dict(name='Demo.inner', destination='theorem_library'),
                                            dict(name='Demo.bookA', destination='theorem_library')])
        return with_child, leaf

    def fixture(self, first, retry=None):
        fixture = {'U0.1:split:splitter': first,
                   'U0.1:plan_review:plan_review': dict(decision='approve', feedback='Fine.'),
                   'U0.1:prover:prover': dict(paper='The premises imply the result.', gaps=[])}
        if retry is not None:
            fixture['U0.1:split:splitter:retry'] = retry
        return fixture

    @unittest.skip("forced leaf mode disabled 2026-11-25: leafness comes from the split")
    def test_leaf_mode_forbids_children(self):
        with_child, leaf = self.plans()
        uid = self.run_unit(2, self.fixture(with_child, leaf))
        self.execute()
        splitter = [payload for role, payload in self.calls if role == 'splitter']
        self.assertEqual(splitter[0]['leaf_mode'], pipeline.LEAF_NOTICE)
        # The plan with a child unit is rejected as a leaf violation and sent back.
        self.assertIn(pipeline.LEAF_ERROR, splitter[1]['coverage_errors'])
        review = [payload for role, payload in self.calls if role == 'plan_review']
        self.assertEqual(len(review), 1)
        self.assertEqual(review[0]['leaf_mode'], pipeline.LEAF_NOTICE)
        self.assertIn('prover', [role for role, _ in self.calls])
        self.assertEqual(self.repo.unit(uid)['status'], 'skeleton')
        self.assertEqual(self.repo.unit(uid)['children'], [])
        with self.repo.read() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM units WHERE id LIKE 'U0.1.%'").fetchone())
        state = pipeline.read(self.run_dir / 'units' / uid / 'state.json')
        self.assertEqual((state['leaf_mode'], state['split_grade'], state['stage']), (True, 2, 'done'))

    def test_children_of_a_leaf_are_never_created(self):
        with_child, _ = self.plans()
        uid = self.run_unit(3, self.fixture(with_child), crash_after='U0.1:close')
        with self.assertRaisesRegex(RuntimeError, 'Simulated crash'):
            self.execute()
        path = self.run_dir / 'units' / uid / 'state.json'
        state = pipeline.read(path)
        state['leaf_mode'] = True  # e.g. a corrupted or hand-edited checkpoint
        pipeline.save(path, state)
        self.args.crash_after = 'U0.1:split'
        with self.assertRaisesRegex(RuntimeError, 'Simulated crash'):
            self.execute()
        with self.repo.read() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM units WHERE id LIKE 'U0.1.%'").fetchone())
        self.assertEqual(pipeline.read(path)['coverage_errors'], [pipeline.LEAF_ERROR])

    def test_non_leaf_unchanged_and_mid_split_keeps_its_plan(self):
        with_child, _ = self.plans()
        uid = self.run_unit(3, self.fixture(with_child), crash_after='U0.1:close')
        with self.assertRaisesRegex(RuntimeError, 'Simulated crash'):
            self.execute()
        splitter = [payload for role, payload in self.calls if role == 'splitter']
        self.assertEqual(len(splitter), 1)
        self.assertNotIn('leaf_mode', splitter[0])
        self.assertNotIn('leaf_mode', [payload for role, payload in self.calls if role == 'plan_review'][0])
        # Recalibrated to a leaf after its split: the unit keeps the approved plan; its child is
        # created, never above the parent's current grade.
        pipeline.configure(self.run_dir)
        with self.repo.connect() as db:
            text, = db.execute('SELECT record FROM units WHERE id=?', (uid,)).fetchone()
            record = json.loads(text) | dict(importance=2, importance_prev=3)
            db.execute('UPDATE units SET record=? WHERE id=?', (json.dumps(record), uid))
        self.args.crash_after = None
        self.execute()
        self.assertEqual(self.repo.unit(uid)['status'], 'skeleton')
        self.assertEqual(self.repo.unit('U0.1.1')['theorems'], ['Demo.inner'])
        self.assertEqual(self.repo.unit('U0.1.1')['importance'], 2)

    def test_plan_grade_of_a_pre_recalibration_split(self):
        uid = self.unit('U0.1', 'active', 2, importance_prev=3)
        unit = pipeline.Unit(self.run_dir, uid, self.args, {}, None)
        self.assertEqual(unit.plan_grade(), 3)  # split before the recalibration: old grade
        unit.state['split_grade'] = 2
        self.assertEqual(unit.plan_grade(), 2)

    def test_queue_order_is_unchanged_by_leaf_mode(self):
        for suffix, grade in ((1, 4), (2, 2), (3, 3)):
            self.unit(f'U0.{suffix}', 'active', grade)
        order = pipeline.queue(self.run_dir, None, 'importance')
        self.assertEqual(order, ['U0.1', 'U0.3', 'U0.2'])
        path = self.run_dir / 'units' / 'U0.2' / 'state.json'
        path.parent.mkdir(parents=True)
        pipeline.save(path, pipeline.initial_state() | dict(stage='split', leaf_mode=True, split_grade=2))
        self.assertEqual(pipeline.queue(self.run_dir, None, 'importance'), order)


if __name__ == '__main__':
    unittest.main(verbosity=2)
