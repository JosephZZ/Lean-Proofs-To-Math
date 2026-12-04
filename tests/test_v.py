"""FIX2: complete Lean-role inputs, idle detection, DeepSeek reply parsing, fidelity prefix."""
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import idle
from json_repair import dsml_nav, parse
import lean_inputs
import lean_verify
import model_client
import pipeline
from rebuild import BASE


class Idle(unittest.TestCase):
    def test_repeated_command_set(self):
        detector = idle.IdleDetector()
        self.assertIsNone(detector.feed([['stmt', 'A'], ['def', 'B']]))
        self.assertIsNone(detector.feed([['def', 'B'], ['stmt', 'A']]))  # a set: order does not matter
        self.assertIsNone(detector.feed([['stmt', 'A']]))
        self.assertIn('3 times', detector.feed([['stmt', 'A'], ['def', 'B']]))

    def test_flat_checks(self):
        """ADDENDUM 4: idle after FLAT_CHECKS checks without more clean declarations than the best so far."""
        detector = idle.IdleDetector()
        compiled = lambda n: dict(output=dict(errors=['e'], sorries=3, axioms=[], clean_declarations=n))
        rejected = dict(output=dict(errors=['Keep the skeleton scope unchanged'], sorries=0))
        self.assertIsNone(detector.feed([['check', 'f0']], [compiled(2)]))
        self.assertIsNone(detector.feed([['check', 'f1']], [compiled(3)]))  # growth: reset
        for i in range(idle.FLAT_CHECKS - 1):
            self.assertIsNone(detector.feed([['check', f'g{i}']], [compiled(i % 4) if i % 2 else rejected]), i)
        self.assertIsNone(detector.feed([['stmt', 'X']], [dict(output='')]))  # not a check
        self.assertIn(f'{idle.FLAT_CHECKS} consecutive', detector.feed([['check', 'last']], [compiled(3)]))

    def test_skeleton_building_is_not_idle(self):
        """U0.4.1: sorries rise while the skeleton is built; each newly closed declaration is progress."""
        detector = idle.IdleDetector()
        for i in range(40):
            # errors and sorries grow, but every third check closes one more declaration
            output = dict(errors=['e'] * i, sorries=i, axioms=[], clean_declarations=i // 3)
            self.assertIsNone(detector.feed([['patch', f'p{i}']], [dict(output=output)]), i)
        self.assertEqual(detector.best, {'reconstruction': 13})

    def test_a_drop_and_recovery_is_not_growth(self):
        detector = idle.IdleDetector()
        compiled = lambda n: dict(output=dict(errors=[], sorries=0, axioms=[], clean_declarations=n))
        detector.feed([['check', 'a']], [compiled(5)])
        for i in range(idle.FLAT_CHECKS - 1):
            self.assertIsNone(detector.feed([['check', f'b{i}']], [compiled(2 + i % 4)]))
        self.assertIsNotNone(detector.feed([['check', 'c']], [compiled(5)]))

    def test_old_results_without_the_measure_are_not_progress(self):
        self.assertIsNone(idle.check_metric(dict(errors=[], sorries=0, axioms=[])))
        self.assertEqual(idle.check_metric(dict(errors=[], sorries=0, axioms=[], clean_declarations=4)), 4)

    def test_fidelity_checks_count_separately(self):
        detector = idle.IdleDetector()
        compiled = lambda n: dict(output=dict(errors=['e'], sorries=1, axioms=[], clean_declarations=n))
        detector.feed([['check', 'main']], [compiled(4)])
        # A fidelity file's first clean declaration is growth for its own file kind.
        detector.feed([['check', 'theorem _root_.v2_fidelity']], [compiled(1)])
        self.assertEqual(detector.flat, 0)
        self.assertEqual(detector.best, {'reconstruction': 4, 'fidelity': 1})

    def test_proposition_checks_have_a_metric(self):
        detector = idle.IdleDetector()
        for n in (3, 2, 1):
            detector.feed([['check', f'P{n}']], [dict(output=dict(errors=['e'] * n, elaborated=False))])
        self.assertEqual(detector.flat, 3)
        self.assertIsNone(detector.feed([['check', 'P0']], [dict(output=dict(errors=[], elaborated=True))]))
        self.assertEqual((detector.flat, detector.best), (0, {'proposition': 1}))

    def test_waive_needs_fresh_evidence(self):
        detector = idle.IdleDetector()
        for _ in range(3):
            detector.feed([['stmt', 'A']])
        self.assertIsNotNone(detector.reason)
        detector.waive()
        self.assertIsNone(detector.feed([['stmt', 'A']]))
        self.assertIsNone(detector.feed([['stmt', 'A']]))
        self.assertIsNotNone(detector.feed([['stmt', 'A']]))

    def test_runaway_guard(self):
        detector = idle.IdleDetector()
        for i in range(idle.RUNAWAY // 10):
            detector.feed([['find', f'x{i}-{j}'] for j in range(10)])
        self.assertTrue(detector.runaway)
        self.assertIsNone(detector.reason)


class DeepSeekReplies(unittest.TestCase):
    def test_dsml_navigation(self):
        reply = ('I will look.\n<｜｜DSML｜｜ calls>\n<｜｜DSML｜｜ invoke name="nav">\n'
                 '<｜｜DSML｜｜ parameter name="command" string="true">find</｜｜DSML｜｜ parameter>\n'
                 '<｜｜DSML｜｜ parameter name="argument" string="true">isRow</｜｜DSML｜｜ parameter>\n'
                 '</｜｜DSML｜｜ parameter name="command" string="true">stmt</｜｜DSML｜｜ parameter>\n'
                 '<｜｜DSML｜｜ parameter name="argument" string="true">A.b</｜DSML｜｜>\n'
                 '</｜｜DSML｜｜ invoke>\n</｜｜DSML｜｜ calls>')
        self.assertEqual(parse(reply), {'nav': [['find', 'isRow'], ['stmt', 'A.b']]})

    def test_dsml_check_body_and_json_command(self):
        lean = 'import X\nimport Lean\n\ntheorem t : a < b ∧ c <|> d := by\n  sorry'
        body = ('<｜｜DSML｜｜ calls>\n<｜｜DSML｜｜ invoke name="check">\n' + lean
                + '\n</｜｜DSML｜｜ parameter>\n</｜｜DSML｜｜ invoke>\n</｜｜DSML｜｜ calls>')
        self.assertEqual(parse(body), {'nav': [['check', lean]]})
        encoded = ('<｜｜DSML｜｜ invoke name="nav">\n<｜｜DSML｜｜ parameter name="command" string="false">'
                   + json.dumps(['check', lean]) + ']}</｜｜DSML｜｜ parameter>\n</｜｜DSML｜｜ invoke>')
        self.assertEqual(parse(encoded), {'nav': [['check', lean]]})

    def test_dsml_parameters_without_invoke_and_unknown_tools(self):
        reply = ('<｜｜DSML｜｜ calls>\n<｜｜DSML｜｜ parameter name="argument" string="true">X</｜｜DSML｜｜ parameter>\n'
                 '<｜｜DSML｜｜ parameter name="command" string="true">find</｜｜DSML｜｜ parameter>\n</｜｜DSML｜｜>\n'
                 '<｜DSML｜｜ invoke name="bash">\n<｜｜DSML｜｜ parameter name="command" string="true">ls</｜｜DSML｜｜ parameter>\n'
                 '</｜｜DSML｜｜ invoke>')
        self.assertEqual(dsml_nav(reply), {'nav': [['find', 'X'], ['bash', 'ls']]})

    def test_dsml_other_bars(self):
        reply = ('<‖DSML‖ calls>\n<‖DSML‖ invoke name="nav">\n'
                 '<‖DSML‖ parameter name="command" string="true">mathlib</‖DSML‖ parameter>\n'
                 '<‖DSML‖ parameter name="argument" string="true">A.b</‖DSML‖ parameter>\n</‖DSML‖ invoke>\n'
                 '<‖DSML‖ parameter name="command" string="true">check</‖DSML‖ parameter>\n'
                 '<‖DSML‖ parameter name="argument" string="true">import X\n\nexample : 1 < 2 ∧ ‖x‖ ≤ 1 := by\n  sorry\n'
                 '</‖DSML‖ parameter>\n</‖DSML‖ calls>')
        self.assertEqual(parse(reply), {'nav': [['mathlib', 'A.b'],
                                                ['check', 'import X\n\nexample : 1 < 2 ∧ ‖x‖ ≤ 1 := by\n  sorry']]})

    def test_missing_closing_bracket(self):
        self.assertEqual(parse('{"nav":[["check","import X\\n[a] {b}"]}'), {'nav': [['check', 'import X\n[a] {b}']]})
        self.assertEqual(parse('{"proposition": "P ∧ [Q]"'), {'proposition': 'P ∧ [Q]'})
        self.assertEqual(parse('{"nav":[["find","a\\"]b\\\\"]}'), {'nav': [['find', 'a"]b\\']]})

    def test_dsml_command_under_another_name(self):
        reply = ('<｜｜DSML｜｜ invoke name="nav">\n<｜｜DSML｜｜ parameter name="name" string="true">check</｜｜DSML｜｜ parameter>\n'
                 '<｜｜DSML｜｜ parameter name="argument" string="true">∀ n : ℕ, n < n + 1</｜｜DSML｜｜ parameter>\n'
                 '</｜｜DSML｜｜ invoke>')
        self.assertEqual(parse(reply), {'nav': [['check', '∀ n : ℕ, n < n + 1']]})

    def test_dsml_more_shapes(self):
        lean = 'import X\n\nexample : True := trivial'
        items = ('<｜｜DSML｜｜ invoke name="nav">\n<｜｜DSML｜｜ parameter name="items" string="false">'
                 + json.dumps([['check', lean]]) + '}</｜｜DSML｜｜ parameter>\n</｜｜DSML｜｜ invoke>')
        self.assertEqual(parse(items), {'nav': [['check', lean]]})
        args = ('<｜DSML｜｜ calls>\n<｜DSML｜｜ parameter name="args" string="false">["find", "a"], ["find", "b"]]'
                '</｜DSML｜｜ parameter>\n</｜DSML｜｜ invoke>\n</｜DSML｜｜ calls>')
        self.assertEqual(parse(args), {'nav': [['find', 'a'], ['find', 'b']]})
        spaced = ('<｜｜DSML｜｜ invoke name="nav">\n<｜｜DSML｜｜ parameter name="cmd" string="true">stmt A.b C</｜｜DSML｜｜ parameter>'
                  '\n</｜｜DSML｜｜ invoke>')
        self.assertEqual(parse(spaced), {'nav': [['stmt', 'A.b', 'C']]})

    def test_bare_command_lists(self):
        self.assertEqual(pipeline.validate_answer('back_translation', [['find', 'x'], ['stmt', 'y']]),
                         {'nav': [['find', 'x'], ['stmt', 'y']]})
        self.assertEqual(pipeline.validate_answer('back_translation', ['mathlib', 'IsPencil']),
                         {'nav': [['mathlib', 'IsPencil']]})

    def test_dsml_wrapped_deliverable(self):
        reply = ('<｜｜DSML｜｜ invoke name="answer">\n<｜｜DSML｜｜ parameter name="json" string="false">'
                 '{"proposition": "∀ n : ℕ, n < n + 1"}</｜｜DSML｜｜ parameter>\n</｜｜DSML｜｜ invoke>')
        self.assertEqual(parse(reply), {'proposition': '∀ n : ℕ, n < n + 1'})

    def test_object_followed_by_text_and_stray_quotes(self):
        self.assertEqual(parse('{"nav": [["stmt", "A"]]}\nThen I will check {it}.'), {'nav': [['stmt', 'A']]})
        self.assertEqual(parse('{"nav": [["stmt", "A"]]}\n{"nav": [["stmt", "B"]]}'), {'nav': [['stmt', 'A']]})
        reply = '{"proposition": "P", "note": "derived from "the group" here, see "x"."}'
        self.assertEqual(parse(reply)['note'], 'derived from "the group" here, see "x".')


class FakeSource:
    def __init__(self, text, signature, constants):
        self.text, self.signature, self.constants = text, signature, constants
        self.separator = True

    def signature_names(self):
        return iter(self.constants)


class FakeMap:
    """decl(id,name,short,kind,project) and sources(id,signature) with source texts."""
    def __init__(self, rows):
        self.db = sqlite3.connect(':memory:')
        self.db.execute('CREATE TABLE decl(id INTEGER PRIMARY KEY, name TEXT, short TEXT, kind TEXT, project INTEGER)')
        self.db.execute('CREATE TABLE sources(id INTEGER PRIMARY KEY, signature TEXT)')
        self.texts = {}
        for i, (name, kind, project, text, signature, constants) in enumerate(rows, 1):
            self.db.execute('INSERT INTO decl VALUES (?,?,?,?,?)', (i, name, name.rsplit('.', 1)[-1], kind, project))
            if project:
                self.db.execute('INSERT INTO sources VALUES (?,?)', (i, signature))
                self.texts[i] = (text, FakeSource(text, signature, constants))

    def query(self, sql, *params):
        return self.db.execute(sql, params)

    def resolve(self, name):
        row = self.db.execute('SELECT id FROM decl WHERE name=?', (name,)).fetchone()
        if not row:
            raise ValueError(f'Unknown declaration {name}')
        return row[0]

    def full_source(self, node):
        if node not in self.texts:
            raise ValueError('No source')
        return self.texts[node]


class Dependencies(unittest.TestCase):
    def setUp(self):
        self.proof = FakeMap([
            ('Demo.target', 'thm', 1, 'theorem target : P Demo.Obj := by secret_proof', 'theorem target : P Demo.Obj :=',
             ['Demo.Obj', 'Demo.P']),
            ('Demo.target._proof_1', 'thm', 1, 'x', 'x', []),
            ('Demo.child', 'thm', 1, 'theorem child : Q := by c', 'theorem child : Q :=', ['Demo.Q']),
            ('Demo.lib', 'thm', 1, 'theorem lib : R := by l', 'theorem lib : R :=', []),
            ('Demo.Obj', 'def', 1, 'def Obj : Type := Nat', 'def Obj : Type :=', []),
            ('Demo.P', 'def', 1, 'def P (x : Obj) : Prop := True', 'def P (x : Obj) : Prop :=', []),
            ('Demo.Q', 'def', 1, 'def Q : Prop := False', 'def Q : Prop :=', []),
            ('Nat.succ_le', 'thm', 0, None, None, []),
            ('Demo.wrap', 'thm', 1, 'theorem wrap : S := by w', 'theorem wrap : S :=', []),
        ])
        self.plan = dict(
            children=[dict(name='Demo.child', statement='Q holds', precise_statement='Q holds precisely',
                           core_idea='by c')],
            existing=[], references=['Demo.lib', 'Demo.target._proof_1'],
            rows=[dict(name='Demo.child', destination='child_unit', target='Demo.child'),
                  dict(name='Demo.lib', destination='theorem_library'),
                  dict(name='Demo.Obj', destination='definition_library'),
                  dict(name='Nat.succ_le', destination='mathlib'),
                  dict(name='Demo.wrap', destination='shell'),
                  dict(name='Demo.target', destination='shell')])
        self.entries = {'Demo.lib': dict(library='theorems', text='R holds', human_name='lemma R'),
                        'Demo.Obj': dict(library='definitions', text='the object', human_name='Obj')}
        self.looked_up = []

    def lookup(self, names):
        self.looked_up.append(list(names))
        return {name: f'{name} : checked' for name in names}

    def test_payload(self):
        deps, defs = lean_inputs.dependencies(self.proof, 'Demo.target', self.plan, [], self.entries, self.lookup)
        by_name = {item['name']: item for item in deps}
        self.assertNotIn('Demo.target', by_name)  # never the target or its helpers
        self.assertNotIn('Demo.target._proof_1', by_name)
        self.assertEqual([item['destination'] for item in deps],
                         ['child_unit', 'theorem_library', 'definition_library', 'shell', 'mathlib'])
        self.assertEqual(by_name['Demo.child']['human']['core_idea'], 'by c')
        self.assertEqual(by_name['Demo.child']['lean_statement'], 'theorem child : Q :=')
        self.assertEqual(by_name['Demo.lib']['human']['library'], 'lemma R: R holds')
        self.assertEqual(by_name['Demo.Obj']['source'], 'def Obj : Type := Nat')
        self.assertEqual(by_name['Nat.succ_le']['lean_statement'], 'Nat.succ_le : checked')
        self.assertIn('not citable', by_name['Demo.wrap']['note'])
        self.assertEqual(self.looked_up, [['Nat.succ_le']])
        # Definitions in the target's statement and in dependency statements, with source.
        self.assertEqual({item['name']: item['source'] for item in defs},
                         {'Demo.P': 'def P (x : Obj) : Prop := True', 'Demo.Q': 'def Q : Prop := False'})
        self.assertNotIn('secret_proof', json.dumps([deps, defs]))

    def test_forbidden_names(self):
        hidden = lean_inputs.forbidden('Demo.target', dict(original='Demo.target', reconstructed_name='Demo.target_rec'))
        for name in ('Demo.target', 'Demo.target._proof_1', 'Demo.target_rec', '_private.M.0.Demo.target'):
            self.assertTrue(lean_inputs.is_forbidden(name, hidden), name)
        for name in ('Demo.targets', 'Demo.child', 'target'):
            self.assertFalse(lean_inputs.is_forbidden(name, hidden), name)


class BackTranslationNavigation(unittest.TestCase):
    def unit(self, run):
        unit = pipeline.Unit.__new__(pipeline.Unit)
        unit.run, unit.uid, unit.directory = run, 'U0', run / 'units' / 'U0'
        unit.directory.mkdir(parents=True)
        unit.path = unit.directory / 'state.json'
        unit.state = dict(stage='back', inner=1, lean=1, acknowledged=0, serial=0, sessions={}, returns=0,
                          skeleton=dict(original='Demo.target', reconstructed_name='Demo.target_rec'))
        unit.env, unit.theorem = {}, 'Demo.target'
        return unit

    def test_target_is_hidden(self):
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
            unit = self.unit(Path(temp))
            found = json.dumps([dict(name='Demo.target', statement='secret'), dict(name='Demo.other')])
            with patch.object(pipeline.nav, 'open_map') as open_map, \
                    patch.object(model_client, 'navigate', return_value=dict(output=found)) as navigate:
                open_map.return_value.__enter__.return_value.resolve.side_effect = ValueError('unknown')
                refused = unit.navigate('back_translation', ['stmt', 'Demo.other', 'Demo.target._proof_2'], 0, 0, 0)
                self.assertTrue(refused['output'].startswith('REFUSED: target'))
                self.assertEqual(navigate.call_count, 0)
                listed = unit.navigate('back_translation', ['find', 'target'], 0, 0, 1)
                self.assertEqual([item['name'] for item in json.loads(listed['output'])], ['Demo.other'])
            with patch.object(pipeline.nav, 'open_map') as open_map, patch.object(
                    model_client, 'navigate', return_value=dict(output={'target': 'Demo.target {x} : P x'})):
                open_map.return_value.__enter__.return_value.resolve.side_effect = ValueError('ambiguous')
                checked = unit.navigate('back_translation', ['mathlib', 'target'], 0, 0, 2)
                self.assertEqual(checked['output'], {'target': 'REFUSED: target theorem'})

    def test_unknown_tool_is_a_refused_step(self):
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
            unit = self.unit(Path(temp))
            result = unit.navigate('lean_prover', ['bash', 'ls'], 0, 0, 0)
            self.assertIn('There is no `bash` tool', result['output'])
            kinds = [row['action'] for row in pipeline.records(unit.directory / 'events.jsonl')]
            self.assertIn('nav_refused', kinds)
            self.assertNotIn('outside_read', kinds)


class Fidelity(unittest.TestCase):
    SKEL = dict(text='import M\nimport Lean\n\nopen X\ntheorem T_rec : True :=\n  sorry\n', original='T',
                fidelity_scope='open X', closing='', context='open X', reconstructed_name='T_rec')

    def test_trusted_prefix_is_restored(self):
        fidelity = lean_verify.fidelity_skeleton('True', self.SKEL)
        self.assertEqual(fidelity['statement_of'], 'T')
        self.assertIn('elab "v2_original_type"', fidelity['context'])
        unchanged = lean_verify.fidelity_candidate(fidelity['text'], fidelity)
        self.assertEqual(unchanged, fidelity['text'])
        proof = 'theorem _root_.v2_fidelity : _root_.v2_fidelity_type := by\n  unfold v2_fidelity_type\n  exact Iff.rfl\n'
        dropped = 'import M\nimport Lean\n\ndef _root_.v2_fidelity_type : Prop := False\n' + proof
        rebuilt = lean_verify.fidelity_candidate(dropped, fidelity)
        self.assertTrue(rebuilt.startswith(fidelity['text'].split('theorem _root_.v2_fidelity')[0]))
        self.assertTrue(rebuilt.endswith(proof))
        self.assertNotIn(':= False', rebuilt)
        self.assertIsNone(lean_verify.fidelity_candidate(self.SKEL['text'], fidelity))

    def test_trusted_prefix_passes_the_command_filter(self):
        """verify() rejects `elab` only after the trusted context, so the unchanged file is accepted."""
        fidelity = lean_verify.fidelity_skeleton('True', self.SKEL)
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp, \
                patch.object(lean_verify, 'compile_file', return_value=([], [], [])) as compile_file, \
                patch.object(lean_verify, 'project_roots', return_value=set()), \
                patch.object(lean_verify, 'admissible', return_value=set()):
            result = lean_verify.verify(Path(temp), fidelity['text'], fidelity, None, 'T', set(), 'nav')
            self.assertEqual(result['errors'], [])
            self.assertEqual(compile_file.call_count, 1)
            written = (Path(temp) / 'nav-check.lean').read_text()
            self.assertIn('let v2stmt := ("T").toName', written)
            injected = fidelity['text'].replace('  first |', '  elab "x" : tactic => pure ()\n  first |')
            self.assertIn('Unsupported reconstruction command',
                          lean_verify.verify(Path(temp), injected, fidelity, None, 'T', set(), 'nav')['errors'][0])


if __name__ == '__main__':
    unittest.main()
