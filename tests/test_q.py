"""PIPE_TASK ADDENDUM 4: progress = clean declarations; an idle Lean prover / back-translation is escalated."""
from argparse import Namespace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import lean_verify
import model_client
import pipeline

CODE = '''
lemma a : 1 = 1 := rfl

/-- doc -/
lemma b : 2 = 2 := by
  v2_gap

theorem c : 3 = 3 := by
  exact bad

lemma d : 4 = 4 := by
  have h : 1 = 1 := rfl
  rfl
'''


class CleanDeclarations(unittest.TestCase):
    def test_count(self):
        # CODE starts with a newline: its line k (1-based) is file line first + k - 1.
        lines = CODE.splitlines()
        first = 10
        line_of = lambda text: first + lines.index(text)
        self.assertEqual(lean_verify.clean_declarations(CODE, first, []), 3)  # b has a gap
        self.assertEqual(lean_verify.clean_declarations(CODE, first, [line_of('  exact bad')]), 2)
        # A goal or error on a declaration's first or last line counts against it.
        self.assertEqual(lean_verify.clean_declarations(CODE, first, [line_of('lemma a : 1 = 1 := rfl'),
                                                                      line_of('  rfl')]), 1)  # c
        # Messages outside the model's declarations (the audit after it) do not count.
        self.assertEqual(lean_verify.clean_declarations(CODE, first, [first + len(lines) + 5]), 3)
        self.assertEqual(lean_verify.clean_declarations(CODE, first, [None], complete=False), 0)


def unit_in(root, stage, **state):
    unit = pipeline.Unit.__new__(pipeline.Unit)
    unit.run, unit.uid, unit.directory = root, 'U0', root / 'units/U0'
    unit.directory.mkdir(parents=True)
    unit.path = unit.directory / 'state.json'
    unit.args = Namespace(stage='write', lang='en')
    editor = dict(paper='p', statement='s', precise_statement='P', correspondence=[])
    unit.state = dict(stage=stage, inner=1, lean=1, serial=4, sessions={'lean_prover': 's1', 'editor': 'e1'},
                      sent={'lean_prover': {'paper': 'x'}}, confirmed=dict(editor=editor, plan={}),
                      skeleton=dict(text='skel', fidelity_scope='scope'), fidelity_skeleton=None,
                      translation_errors=[], **state)
    unit.checkpoint = lambda stage=None, **fields: unit.state.update(fields, **({'stage': stage} if stage else {}))
    return unit


class Escalation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.calls = []

    def run_stage(self, unit, outcome):
        def model(this, role, payload):
            self.calls.append((role, payload, model_client.MODELS[role]))
            if isinstance(outcome, Exception):
                raise outcome
            return outcome
        with patch.object(pipeline.Unit, 'model', model), \
             patch.object(pipeline.Unit, 'lean_role_inputs', lambda self, plan, editor: ([], [])), \
             patch.object(pipeline.Unit, 'standard_tools', lambda self, *a: []), \
             patch.dict(model_client.MODELS, lean_prover='gpt-x', back_translation='gpt-x'), \
             patch.dict(model_client.ESCALATION, lean_prover=('claude-opus-5-5', 'high'),
                        back_translation=('claude-opus-5-5', 'high')):
            unit.step()

    def test_idle_lean_prover_continues_on_opus_from_its_last_file(self):
        unit = unit_in(self.root, 'lean')
        (unit.directory / 'prover-last-1.lean').write_text('partial proof')
        self.run_stage(unit, pipeline.IdleEscalation('lean_prover', 'flat', 'partial proof'))
        s = unit.state
        self.assertEqual((s['stage'], s['lean'], s['serial'], s['escalated'], s['escalation_cause']),
                         ('lean', 2, 5, True, 'idle'))
        self.assertNotIn('lean_prover', s['sessions'])
        self.assertEqual((unit.directory / 'prover-last-2.lean').read_text(), 'partial proof')
        final = dict(reconstructed='done', report={})
        self.run_stage(unit, final)
        role, payload, model = self.calls[-1]
        self.assertEqual(model, 'claude-opus-5-5')
        self.assertEqual(payload['escalation'], pipeline.IDLE_ESCALATION_TASK)
        self.assertEqual(payload['previous_reconstructed'], 'partial proof')
        self.assertEqual(unit.state['stage'], 'verify')

    def test_idle_back_translation_continues_on_opus(self):
        unit = unit_in(self.root, 'back')
        self.run_stage(unit, pipeline.IdleEscalation('back_translation', 'flat', 'P x'))
        self.assertEqual((unit.state['stage'], unit.state['back_escalated'], unit.state['serial']), ('back', True, 5))
        with patch.object(pipeline.Unit, 'check_proposition', lambda self, p: dict(errors=[])), \
             patch.object(lean_verify, 'fidelity_skeleton', lambda p, skel: dict(text=p)):
            self.run_stage(unit, dict(proposition='P y'))
        role, payload, model = self.calls[-1]
        self.assertEqual((role, model), ('back_translation', 'claude-opus-5-5'))
        self.assertEqual((payload['previous_attempt'], payload['escalation']), ('P x', pipeline.BACK_ESCALATION_TASK))
        self.assertEqual(unit.state['stage'], 'lean')


if __name__ == '__main__':
    unittest.main()
