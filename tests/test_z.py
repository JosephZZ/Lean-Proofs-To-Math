"""PIPE_TASK ADDENDUM 3: one Lean pass (no rounds), the editor's single paper patch, escalation, additions."""
from argparse import Namespace
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

import model_client
import pipeline


def unit_in(root, **state):
    unit = pipeline.Unit.__new__(pipeline.Unit)
    unit.run, unit.uid, unit.directory = root, 'U0', root / 'units/U0'
    unit.directory.mkdir(parents=True)
    (root / 'manifest.json').write_text('{}')  # not a transcribe run
    unit.path = unit.directory / 'state.json'
    unit.args = Namespace(stage='write', lang='en')
    unit.state = dict(stage='verify', inner=1, lean=1, serial=0, sessions={'lean_prover': 's1', 'editor': 'e1'},
                      sent={'lean_prover': {'paper': 'x'}}, **state)
    unit.checkpoint = lambda stage=None, **fields: unit.state.update(fields, **({'stage': stage} if stage else {}))
    return unit


def report(passed, lean_details=(), math_steps=(), stuck=''):
    model = dict(compilation='', sorry_goals=[], deviations=[], proposals=[], lean_notes=[], library_issues=[],
                 additions=dict(lean_details=list(lean_details), math_steps=list(math_steps)), stuck=stuck)
    return dict(passed=passed, errors=[] if passed else ['e'], sorries=0, model_report=model)


def checked(statement='P', paper='paper'):
    editor = dict(precise_statement=statement, paper=paper)
    return dict(confirmed=dict(editor=editor, plan={}), reconstructed='proof', report=report(True))


class OnePass(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_default_is_one_pass_and_rounds_are_opt_in(self):
        unit = unit_in(self.root)
        self.assertTrue(unit.one_pass)
        unit.args = Namespace(stage='write', lean_rounds=True)
        self.assertFalse(unit.one_pass)

    def test_complete_proof_without_additions_closes_without_editor(self):
        unit = unit_in(self.root)
        unit.after_one_pass(report(True), checked())
        self.assertEqual((unit.state['stage'], unit.state['outcome']), ('close', 'passed'))
        self.assertEqual(unit.state['additions']['metrics']['math_steps_count'], 0)

    def test_additions_go_to_one_editor_patch(self):
        unit = unit_in(self.root)
        unit.after_one_pass(report(True, ['coercion ℕ → ℝ'], ['Since f is continuous, ...']), checked())
        self.assertEqual(unit.state['stage'], 'lean_editor')
        additions = json.loads((unit.directory / 'lean-additions-1.json').read_text())
        self.assertEqual(additions['metrics'], dict(lean_details_count=1, lean_details_chars=14,
                                                    math_steps_count=1, math_steps_chars=26))
        events = [json.loads(line) for line in (unit.directory / 'events.jsonl').read_text().splitlines()]
        self.assertTrue(any(e['action'] == 'additions' and e['math_steps_count'] == 1 for e in events))

    def lean_editor(self, statement):
        unit = unit_in(self.root, last_verified=checked(), report=report(True, math_steps=['step']),
                       additions=dict(lean_details=[], math_steps=['step']))
        unit.state['stage'] = 'lean_editor'
        patched = dict(precise_statement=statement, paper='patched paper')
        with patch.object(pipeline.Unit, 'model', lambda self, role, payload: patched), \
             patch.object(pipeline.Unit, 'editor_payload', lambda self: {}), \
             patch.object(pipeline.Unit, 'stop_if_withdrawn', lambda self: None), \
             patch.object(pipeline.Unit, 'confirm_writing', lambda self, editor: ({'rows': []}, [])):
            unit.step()
        return unit

    def test_patch_with_same_statement_closes_with_patched_paper(self):
        unit = self.lean_editor('P')
        self.assertEqual((unit.state['stage'], unit.state['outcome']), ('close', 'passed'))
        self.assertEqual(unit.state['closing']['confirmed']['editor']['paper'], 'patched paper')
        self.assertEqual(unit.state['closing']['reconstructed'], 'proof')

    def test_patch_that_changes_the_statement_reruns_back_translation_only(self):
        unit = self.lean_editor('P′')
        self.assertEqual((unit.state['stage'], unit.state['final_patch'], unit.state['lean']), ('back', 'auto', 2))
        # The re-check of the verified proof: fidelity fails by tactic -> the prover once, then close.
        unit.state['stage'] = 'verify'
        unit.after_one_pass(report(False), checked('P′'))
        self.assertEqual((unit.state['stage'], unit.state['final_patch']), ('lean', 'prover'))
        unit.after_one_pass(report(False), checked('P′'))
        self.assertEqual(unit.state['stage'], 'close')
        self.assertEqual(unit.state['closing']['confirmed']['editor']['precise_statement'], 'P')

    def test_incomplete_proof_is_escalated_once_then_closed_open(self):
        unit = unit_in(self.root)
        (unit.directory / 'prover-last-1.lean').write_text('partial')
        with patch.dict(model_client.ESCALATION, lean_prover=('claude-opus-5-5', 'high')), \
             patch.dict(model_client.MODELS, lean_prover='claude-sonnet-5-5'):
            unit.after_one_pass(report(False, stuck='step 3'), checked())
            self.assertEqual((unit.state['stage'], unit.state['lean'], unit.state['escalated']), ('lean', 2, True))
            self.assertNotIn('lean_prover', unit.state['sessions'])
            self.assertNotIn('lean_prover', unit.state['sent'])
            self.assertEqual((unit.directory / 'prover-last-2.lean').read_text(), 'partial')
            unit.after_one_pass(report(False), checked())
        self.assertEqual((unit.state['stage'], unit.state['outcome']), ('close', 'lean_open'))

    def test_no_escalation_to_the_same_model(self):
        unit = unit_in(self.root)
        current = (model_client.MODELS['lean_prover'], model_client.EFFORTS['lean_prover'])
        with patch.dict(model_client.ESCALATION, lean_prover=current):
            unit.after_one_pass(report(False), checked())
        self.assertEqual((unit.state['stage'], unit.state['outcome']), ('close', 'lean_open'))

    def test_override_restores_the_role_model(self):
        before = model_client.MODELS['lean_prover'], 'lean_prover' in model_client.CLAUDE_ROLES
        with model_client.override('lean_prover', 'claude-opus-5-5', 'high'):
            self.assertIn('lean_prover', model_client.CLAUDE_ROLES)
            self.assertEqual(model_client.EFFORTS['lean_prover'], 'high')
        self.assertEqual((model_client.MODELS['lean_prover'], 'lean_prover' in model_client.CLAUDE_ROLES), before)

    def test_schema_accepts_additions(self):
        answer = dict(reconstructed='x', report=report(True, ['a'], ['b'])['model_report'])
        self.assertEqual(pipeline.validate_answer('lean_prover', answer), answer)


if __name__ == '__main__':
    unittest.main()
