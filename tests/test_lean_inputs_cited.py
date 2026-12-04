"""LEAN_INPUTS: the Lean prover gets only the dependencies our text cites (default), or everything (`all`)."""
from argparse import Namespace
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import lean_inputs
import model_client
import pipeline

PAPER = '''We apply Demo.Lib.citedByName to the pencil.

By (A16) the bound holds, and the shortName lemma gives the rest.

Every nonzero ideal of the ring has finite index in the ring of integers.'''

CORRESPONDENCE = [dict(human='the pencil identity', lean='Demo.Lib.inCorrespondence')]
APPENDIX = [dict(name='Demo.Book.byLabel', level=1, statement='(A16) The bound holds.', proof='', reason='r')]


def dep(name, destination, human=None):
    item = dict(name=name, destination=destination, lean_statement=f'{name} : True')
    if human is not None:
        item['human'] = human
    return item


DEPENDENCIES = [
    dep('Demo.child', 'child_unit'),
    dep('Demo.existing', 'existing_unit'),
    dep('Demo.Def.notation', 'definition_library'),
    dep('Demo.Lib.citedByName', 'theorem_library'),
    dep('Demo.Lib.inCorrespondence', 'bookkeeping'),
    dep('Demo.Lib.shortName', 'theorem_library'),
    dep('Demo.Book.byLabel', 'bookkeeping'),
    dep('Demo.Book.byStatement', 'bookkeeping',
        dict(library='every nonzero ideal of the ring has finite index in the ring of integers')),
    dep('Demo.Book.uncited', 'bookkeeping', dict(library='a completely unrelated statement about measures')),
    dep('Demo.shellWrap', 'shell'),
    dep('Real.exp_mul', 'mathlib'),
    dep('Demo.ref', 'reference'),
]


class PaperCited(unittest.TestCase):
    def test_filter_rules(self):
        kept, audit = lean_inputs.paper_cited(DEPENDENCIES, PAPER, CORRESPONDENCE, APPENDIX)
        reasons = {entry['name']: entry for entry in audit['entries']}
        self.assertEqual([item['name'] for item in kept], [
            'Demo.child', 'Demo.existing', 'Demo.Def.notation', 'Demo.Lib.citedByName',
            'Demo.Lib.inCorrespondence', 'Demo.Lib.shortName', 'Demo.Book.byLabel', 'Demo.Book.byStatement',
            'Demo.ref'])
        self.assertEqual(reasons['Demo.child']['reason'], 'always kept (child_unit)')
        self.assertEqual(reasons['Demo.Lib.citedByName']['reason'], 'lean_name in paper')
        self.assertEqual(reasons['Demo.Lib.inCorrespondence']['reason'], 'lean_name in correspondence')
        self.assertEqual(reasons['Demo.Lib.shortName']['reason'], 'short_name match')
        self.assertIn('appendix label A16', reasons['Demo.Book.byLabel']['reason'])
        self.assertTrue(reasons['Demo.Book.byStatement']['reason'].startswith('statement overlap'))
        self.assertFalse(reasons['Demo.Book.uncited']['keep'])
        self.assertTrue(reasons['Demo.Book.uncited']['reason'].startswith('not cited'))
        self.assertFalse(reasons['Demo.shellWrap']['keep'])
        self.assertEqual(reasons['Real.exp_mul']['reason'], 'mathlib: dropped')
        self.assertTrue(reasons['Demo.ref']['flag'])
        self.assertEqual(audit['counts']['bookkeeping/dropped'], 1)
        self.assertEqual(audit['counts']['mathlib/dropped'], 1)
        self.assertEqual(len(audit['entries']), len(DEPENDENCIES))

    def test_short_name_must_be_unique_and_long(self):
        deps = [dep('A.shortName', 'theorem_library'), dep('B.shortName', 'theorem_library'),
                dep('C.foo', 'theorem_library')]
        kept, _ = lean_inputs.paper_cited(deps, 'shortName and foo are used', [], [])
        self.assertEqual(kept, [])

    def test_label_needs_word_boundary(self):
        deps = [dep('Demo.Book.byLabel', 'bookkeeping')]
        kept, _ = lean_inputs.paper_cited(deps, 'see (A160) and A16b', [], APPENDIX)
        self.assertEqual(kept, [])
        kept, _ = lean_inputs.paper_cited(deps, 'see A16, then', [], APPENDIX)
        self.assertEqual(kept, deps)

    def test_appendix_labels(self):
        self.assertEqual(lean_inputs.appendix_labels([
            dict(name='x', statement='**(A3a)** text'), dict(name='y', statement='Fact F2: text'),
            dict(name='z', statement='no label')]), {'x': 'A3a', 'y': 'Fact F2'})


def lean_unit(root):
    unit = pipeline.Unit.__new__(pipeline.Unit)
    unit.run, unit.uid, unit.directory = root, 'U0', root / 'units/U0'
    unit.directory.mkdir(parents=True)
    unit.path = unit.directory / 'state.json'
    unit.args = Namespace(stage='write', lang='en')
    editor = dict(paper=PAPER, statement='s', precise_statement='P', correspondence=CORRESPONDENCE,
                  appendix=APPENDIX)
    unit.state = dict(stage='lean', inner=1, lean=1, serial=4, sessions={}, sent={},
                      confirmed=dict(editor=editor, plan={}),
                      skeleton=dict(text='skel', fidelity_scope='scope'), fidelity_skeleton=None,
                      translation_errors=[])
    unit.checkpoint = lambda stage=None, **fields: unit.state.update(fields, **({'stage': stage} if stage else {}))
    return unit


class LeanStagePayload(unittest.TestCase):
    def run_lean(self, mode):
        temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(temp.cleanup)
        unit = lean_unit(Path(temp.name))
        calls = []

        def model(this, role, payload):
            calls.append(payload)
            return dict(reconstructed='done', report={})
        tools = [dict(name='Real.exp_mul', origin='mathlib')]
        env = {} if mode is None else {'LEAN_INPUTS': mode}
        with patch.dict(os.environ, env), \
             patch.object(pipeline.Unit, 'model', model), \
             patch.object(pipeline.Unit, 'lean_role_inputs',
                          lambda self, plan, editor: ([dict(item) for item in DEPENDENCIES], [dict(name='D')])), \
             patch.object(pipeline.Unit, 'standard_tools', lambda self, *a: tools), \
             patch.dict(model_client.MODELS, lean_prover='gpt-x'):
            if mode is None:
                os.environ.pop('LEAN_INPUTS', None)
                with patch.dict(pipeline.rhconfig.FILE_VALUES, clear=True):
                    unit.step()
            else:
                unit.step()
        return unit, calls[-1]

    def test_default_is_paper_cited(self):
        unit, payload = self.run_lean(None)
        self.assertNotIn('standard_tools', payload)
        names = [item['name'] for item in payload['dependencies']]
        self.assertNotIn('Real.exp_mul', names)
        self.assertNotIn('Demo.Book.uncited', names)
        self.assertIn('Demo.child', names)
        self.assertEqual(payload['definitions'], [dict(name='D')])
        written = json.loads((unit.directory / 'lean-inputs-1.json').read_text())
        self.assertEqual((written['mode'], written['dependencies']), ('paper_cited', payload['dependencies']))
        audit = json.loads((unit.directory / 'lean-inputs-1-audit.json').read_text())
        self.assertEqual(len(audit['entries']), len(DEPENDENCIES))
        self.assertEqual(unit.state['stage'], 'verify')

    def test_all_restores_previous_inputs(self):
        unit, payload = self.run_lean('all')
        self.assertEqual(payload['standard_tools']['tools'], [dict(name='Real.exp_mul', origin='mathlib')])
        self.assertEqual(len(payload['dependencies']), len(DEPENDENCIES))
        self.assertFalse((unit.directory / 'lean-inputs-1-audit.json').exists())

    def test_unknown_mode_is_rejected(self):
        with patch.dict(os.environ, {'LEAN_INPUTS': 'some'}):
            with self.assertRaisesRegex(ValueError, 'LEAN_INPUTS'):
                pipeline.lean_input_mode()


if __name__ == '__main__':
    unittest.main(verbosity=2)
