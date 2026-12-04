"""Mock-only acceptance tests for the role pipeline, Lean audit and monitor."""
from argparse import Namespace
from array import array
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from json_repair import parse
import lean_verify
import model_client
import nav
import idle
import pipeline
from rebuild import BASE, INDEX
import source
import store
from watch import append, inspect, records


LEAN = """import Mathlib.Logic.Basic
import Batteries.Data.Array.Pairwise

theorem bridge : True := True.intro

namespace Demo
universe u
open Classical
section
variable (α : Type u)
include α
theorem child : True := bridge
end
end Demo

namespace Demo
theorem math : True := True.intro
theorem wrap : True := And.left (And.intro (child Nat) math)
theorem outer : True := wrap
theorem unrelated : True := True.intro
end Demo

theorem riemannHypothesis : True := fact_iff.mp ⟨Demo.outer⟩
"""


def setup_map(path, project, *, presentation=False):
    path.mkdir()
    file = project / 'src/Fixture.lean'
    file.parent.mkdir(parents=True)
    lean_source = LEAN
    if presentation:
        lean_source = LEAN.replace(
            'theorem wrap : True := And.left (And.intro (child Nat) math)',
            'theorem bookA : True := True.intro\n'
            'theorem bookB : True := True.intro\n'
            'theorem inner : True := child Nat\n'
            'theorem wrap : True := And.left (And.intro inner bookA)',
        ).replace('fact_iff.mp ⟨Demo.outer⟩',
                  'And.left (And.intro Demo.outer (And.intro Demo.bookA Demo.bookB))')
    file.write_text(lean_source)
    output = project / '.lake/build/lib/lean'
    output.mkdir(parents=True)
    subprocess.run(['lake', 'env', 'lean', f'--root={file.parent}', '-o', str(output / 'Fixture.olean'),
                    '-i', str(output / 'Fixture.ilean'), str(file)], cwd=source.PROJECT, check=True)
    with sqlite3.connect(path / 'index.sqlite') as db, sqlite3.connect(
            (INDEX / 'index.sqlite').as_uri() + '?mode=ro', uri=True) as original:
        for sql, in original.execute("SELECT sql FROM sqlite_master WHERE type='table'"):
            db.execute(sql)
        names = ('riemannHypothesis', 'Demo.child', 'bridge', 'Demo.unrelated',
                 'Demo.outer', 'Demo.wrap', 'Demo.math')
        if presentation:
            names += ('Demo.inner', 'Demo.bookA', 'Demo.bookB')
        lines = {line.split()[1]: i for i, line in enumerate(lean_source.splitlines(), 1)
                 if line.startswith('theorem ')}
        for i, name in enumerate(names):
            lineno = lines[name.rsplit('.', 1)[-1]]
            if i < 3:
                parent = i - 1 if i else None
                exits = [0, 4, 5, 7, 8, 9] if presentation and i == 0 else [i]
                for table in ('unit', 'raw_unit'):
                    db.execute(f'INSERT INTO {table} VALUES (?,?,?,?,?,?)',
                               (i, parent, 3-i, 1, 'unit', json.dumps(exits)))
                db.execute('INSERT INTO dom VALUES (?,?,?,?,?,?,?)', (i, parent, i, 3-i, 3-i, 1, i))
                db.execute('INSERT INTO membership VALUES (?,?)', (i, i))
            db.execute('INSERT INTO decl VALUES (?,?,?,?,?,?,?)',
                       (i, name, name.rsplit('.')[-1], 'thm', 1, 'Fixture.lean', lineno))
            db.execute('INSERT INTO sources VALUES (?,?,?,?,?,?)', (
                i, f'theorem {name} : True :=', '', 'thm', 'Fixture.lean', lineno))
    # T → outer → wrap → (child, math), plus child → bridge.
    forward = ([4], [2], [], [], [5], [1, 6], [])
    if presentation:
        forward = ([4, 8, 9], [2], [], [], [5], [7, 8], [], [1], [], [])
    reverse = tuple([node for node, uses in enumerate(forward) if i in uses] for i in range(len(names)))
    packed = array('I', [len(names), sum(map(len, forward))])
    for adjacency in (forward, reverse):
        packed.extend(sum(map(len, adjacency[:i])) for i in range(len(names) + 1))
        packed.extend(node for uses in adjacency for node in uses)
    flags = bytes([1, 1, 1] + [0] * (len(names) - 3))
    (path / 'uses.bin').write_bytes(packed.tobytes() + flags + bytes(-len(flags) % 4))


def split(**data):
    return dict(statement='成立', precise_statement='真命题成立', core_idea='由辅助结论得到', proof_outline='先得到辅助结论，再推出命题。',
                children=[], existing=[], references=[], library=[], rows=[]) | data


def edit(**data):
    return dict(statement='成立', precise_statement='真命题成立', core_idea='由辅助结论得到',
                key_formulas=[], paper='用辅助结论推出命题。', importance=5, child_grades=[],
                correspondence=[], library=[], report_handled=True) | data


def lean(code):
    return dict(reconstructed=code, report=dict(compilation='', sorry_goals=[], deviations=[],
                                               proposals=[], lean_notes=[], library_issues=[]))


def navigation_unit(run, stage, uid='U0'):
    unit = pipeline.Unit.__new__(pipeline.Unit)
    unit.run, unit.uid, unit.directory = run, uid, run / 'units' / uid
    unit.directory.mkdir(parents=True)
    unit.path = unit.directory / 'state.json'
    unit.state = dict(stage=stage, inner=1, lean=1, acknowledged=0, serial=0, sessions={}, returns=2)
    unit.env = {}
    return unit


class Workflow(unittest.TestCase):
    def test_cli_tool_events_are_refused(self):
        events = [
            ('splitter', {'type': 'item.started', 'item': {'type': 'command_execution', 'command': 'blocked'}}),
            ('lean_prover', {'type': 'item.updated', 'item': {'type': 'collab_tool_call'}}),
            ('splitter', {'type': 'item.completed', 'item': {'type': 'mcp_tool_call'}}),
            ('editor', {'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': 'blocked'}]}}),
        ]
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
            directory = Path(temp)
            (directory / 'fake.strace').touch()
            for role, event in events:
                process = subprocess.CompletedProcess([], 0, stdout=json.dumps(event), stderr='')
                alarms = []
                with patch.object(model_client.subprocess, 'run', return_value=process):
                    with self.assertRaisesRegex(RuntimeError, 'Unauthorized tool activity'):
                        model_client.call(role, {}, None, directory, 'en',
                                          lambda kind, *a, **kw: alarms.append(kind), 'fake.strace')
                self.assertIn('tool_attempt', alarms)

    def test_unlimited_navigation(self):
        approve = dict(decision='approve', feedback='Looks good')
        for stage, role, final in (('split', 'splitter', split()), ('plan_review', 'plan_review', approve)):
            with self.subTest(role=role), tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
                unit = navigation_unit(Path(temp), stage)
                key = f'U0:{stage}:{role}'
                commands = [['uses', f'Demo.input{i}'] for i in range(100)]
                unit.fixture = {f'{key}:nav:0': {'nav': commands}, key: final}
                with patch.object(model_client, 'navigate', side_effect=lambda role, args, *_: dict(output=args)):
                    self.assertEqual(unit.model(role, {}), final)
                self.assertEqual(pipeline.read(unit.directory / 'nav-0-0.json'),
                                 [dict(output=args) for args in commands])
                self.assertEqual(records(unit.run / 'alarms.jsonl'), [])
                self.assertEqual(unit.state['stage'], stage)

    def test_unlimited_navigation_resumes_old_cache(self):
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
            unit = navigation_unit(Path(temp), 'split')
            commands = [['uses', f'Demo.input{i}'] for i in range(35)]
            old_results = [dict(output=args) for args in commands[:30]]
            pipeline.save(unit.directory / 'call-0-splitter-0.json',
                          dict(answer={'nav': commands}, session='mock-U0-splitter'))
            pipeline.save(unit.directory / 'nav-0-0.json', old_results + [{'notice': 'Old navigation cap'}])
            unit.fixture = {'U0:split:splitter': split()}
            with patch.object(model_client, 'navigate', side_effect=lambda role, args, *_: dict(output=args)) as call:
                self.assertEqual(unit.model('splitter', {}), split())
            self.assertEqual([c.args[1] for c in call.call_args_list], commands[30:])
            self.assertEqual(pipeline.read(unit.directory / 'nav-0-0.json'),
                             [dict(output=args) for args in commands])

    def test_navigation_loop_alarms(self):
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
            run = Path(temp)
            unit = navigation_unit(run, 'split')
            other = navigation_unit(run, 'split', 'U0.1')
            alarm_path = run / 'alarms.jsonl'
            (run / 'map').mkdir()
            with sqlite3.connect(run / 'map/index.sqlite') as db:
                db.execute('CREATE TABLE decl(id INTEGER PRIMARY KEY, name TEXT, short TEXT)')
                db.execute("INSERT INTO decl VALUES (1, 'Demo.target', 'target')")
            repeated = [['uses', 'Demo.repeat'], ['def', 'Demo.repeat']]
            commands = [['stmt', 'Demo.target' if i % 2 else 'target', f'Demo.input{i}'] for i in range(10)]
            # Counts stay separate between roles and units, and span review or revision rounds.
            unit.event('nav', 'find target', 'plan_review', args=['find', 'target'])
            other.event('nav', 'find target', 'splitter', args=['find', 'target'])
            unit.fixture = {'U0:split:splitter:nav:0': {'nav': commands + repeated}, 'U0:split:splitter': split()}
            with patch.object(model_client, 'navigate', return_value={'output': ''}):
                unit.model('splitter', {})
                self.assertEqual(records(alarm_path), [])
                unit.state['inner'] = 2
                unit.fixture['U0:split:splitter:nav:0'] = {'nav': [['find', 'target'], *repeated]}
                unit.fixture['U0:split:splitter'] = split(core_idea='Revised idea')
                unit.model('splitter', {})
            self.assertCountEqual([(row['kind'], row['detail']) for row in records(alarm_path)], [
                ('revisit', ['splitter', 'Demo.target']),
                ('repeated_nav', ['splitter', repeated[0]]),
                ('repeated_nav', ['splitter', repeated[1]]),
            ])
            self.assertEqual(unit.state['stage'], 'split')
            for i in range(2):
                unit.event('outside_read', 'Refused', 'splitter', path=f'blocked-{i}')
            inspect(run)
            self.assertFalse(unit.pause_if_needed())
            unit.state['acknowledged'] = len(records(alarm_path))
            for i in range(2, 5):
                unit.event('outside_read', 'Refused', 'splitter', path=f'blocked-{i}')
                inspect(run)
                self.assertEqual(unit.pause_if_needed(), i == 4)

    def test_navigation_idle_detection(self):
        """No fixed step cap: only idling (a repeated command set, flat checks) asks for the answer."""
        report = dict(compilation='ok', sorry_goals=[], deviations=[], proposals=[], lean_notes=[], library_issues=[])
        final = dict(reconstructed='file', report=report)
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
            unit = navigation_unit(Path(temp), 'lean')
            unit.fixture = {f'U0:lean:lean_prover:nav:{i}': {'nav': [['uses', f'input-{i}']]} for i in range(80)}
            unit.fixture['U0:lean:lean_prover'] = final
            with patch.object(model_client, 'navigate', return_value={'output': ''}) as navigate:
                self.assertEqual(unit.model('lean_prover', {}), final)
            self.assertEqual(navigate.call_count, 80)
            self.assertFalse([row for row in records(unit.directory / 'events.jsonl') if row['action'] == 'limit'])
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
            unit = navigation_unit(Path(temp), 'lean')
            unit.fixture = {f'U0:lean:editor:nav:{i}': {'nav': [['stmt', 'Demo.same']]} for i in range(10)}
            with patch.object(model_client, 'navigate', return_value={'output': ''}) as navigate:
                with self.assertRaises(pipeline.Paused):
                    unit.model('editor', {})
            self.assertEqual(navigate.call_count, 3)
            self.assertIn('Idle navigation detected', (unit.directory / 'nav-0-2.json').read_text())
            self.assertIn('Navigation is closed', (unit.directory / 'nav-0-3.json').read_text())
            kinds = [row.get('kind') for row in records(unit.directory / 'events.jsonl') if row['action'] == 'limit']
            self.assertEqual(kinds, ['nav_idle', 'nav_idle_ignored'])
            self.assertEqual(unit.state['stage'], 'paused')
            self.assertEqual(unit.state['serial'], 1)

    def test_idle_lean_prover_is_escalated_not_asked_to_finish(self):
        """ADDENDUM 4: an idle Lean prover gets no final-answer notice; it is escalated."""
        flat = dict(errors=['e'], sorries=2, axioms=[], clean_declarations=1)
        report = dict(compilation='ok', sorry_goals=[], deviations=[], proposals=[], lean_notes=[], library_issues=[])
        final = dict(reconstructed='file', report=report)
        checks = idle.FLAT_CHECKS
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
            unit = navigation_unit(Path(temp), 'lean')
            unit.fixture = {f'U0:lean:lean_prover:nav:{i}': {'nav': [['check', f'file {i}']]} for i in range(30)}
            with patch.object(model_client, 'navigate', side_effect=[dict(output=flat)] * 30), \
                 patch.dict(model_client.MODELS, lean_prover='gpt-x'):
                with self.assertRaises(pipeline.IdleEscalation) as raised:
                    unit.model('lean_prover', {})
            self.assertEqual(raised.exception.last, f'file {checks}')  # the first check is growth
            self.assertTrue((unit.directory / f'nav-0-{checks}.json').exists())
            self.assertNotIn('notice', (unit.directory / f'nav-0-{checks}.json').read_text())
        # Already on the escalation model: pause, and on resume continue navigating from that step.
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
            unit = navigation_unit(Path(temp), 'lean')
            unit.fixture = {f'U0:lean:lean_prover:nav:{i}': {'nav': [['check', f'file {i}']]} for i in range(checks + 3)}
            unit.fixture['U0:lean:lean_prover'] = final
            escalation = model_client.ESCALATION['lean_prover']
            with patch.object(model_client, 'navigate', side_effect=[dict(output=flat)] * 40), \
                 patch.dict(model_client.MODELS, lean_prover=escalation[0]), \
                 patch.dict(model_client.EFFORTS, lean_prover=escalation[1]):
                with self.assertRaises(pipeline.Paused):
                    unit.model('lean_prover', {})
                self.assertEqual(unit.state['idle_waived'], {'0': checks})
                unit.state['stage'] = 'lean'
                self.assertEqual(unit.model('lean_prover', {}), final)
            self.assertEqual(unit.state['serial'], 1)

    def test_stage_retries_and_navigation_permissions(self):
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
            run = Path(temp)
            unit = navigation_unit(run, 'split')
            for kind in ('coverage', 'editor_check', 'structure'):
                stage = 'split' if kind == 'coverage' else 'editor'
                unit.state.update(stage=stage, retries={})
                for attempt in range(1, 6):
                    if kind == 'structure':
                        unit.return_structure({'structure_suggestion': 'change plan'})
                    else:
                        unit.retry_stage(kind, stage)
                    self.assertEqual(unit.state['stage'], stage if attempt < 5 else 'paused')
                    alarms = {row['kind'] for row in records(run / 'alarms.jsonl')}
                    self.assertEqual(kind + '_retry' in alarms, attempt >= 3)
            unit.state.update(stage='editor', returns=0, inner=3)
            unit.return_structure({'structure_suggestion': 'change plan'})
            self.assertEqual((unit.state['stage'], unit.state['inner']), ('split', 1))
        with self.assertRaisesRegex(ValueError, 'outside role permissions'):
            model_client.navigate('lean_prover', ['proof', 'Demo.outer'], {})
        with self.assertRaisesRegex(ValueError, 'outside role permissions'):
            model_client.navigate('splitter', ['check', 'file contents'], {}, lambda _: {})

    def test_resumed_payload_and_latex(self):
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
            run = Path(temp)
            unit = pipeline.Unit.__new__(pipeline.Unit)
            unit.run, unit.uid, unit.directory = run, 'U0', run / 'units/U0'
            unit.directory.mkdir(parents=True)
            unit.path = unit.directory / 'state.json'
            unit.state = dict(stage='split', inner=1, lean=1, acknowledged=0, serial=0, sessions={})
            unit.fixture = None
            unit.args = Namespace(lang='en')
            with patch.object(model_client, 'sandbox_path', return_value=run), patch.object(
                    model_client, 'call', return_value=(split(), 'example-session', {})) as call:
                unit.model('splitter', {'observation': {'rows': {}}, 'draft': 'old'})
                unit.model('splitter', {'observation': {'rows': {}}, 'draft': 'new'})
                self.assertIn('observation', call.call_args_list[0].args[1])
                self.assertNotIn('observation', call.call_args.args[1])
                self.assertEqual(call.call_args.args[1]['draft'], 'new')
        self.assertEqual(parse(r'{"text":"$\theta + \frac{a}{b} + \alpha$"}')['text'],
                         r'$\theta + \frac{a}{b} + \alpha$')
        repaired = parse('Answer:\n```json\n' + r'{"paper":"\theta \\frac","line":"a\nb",}' + '\n```')
        self.assertEqual(parse('{"paper":"First paragraph.\n\nSecond paragraph."}')['paper'],
                         'First paragraph.\n\nSecond paragraph.')
        self.assertEqual(repaired, {'paper': r'\theta \frac', 'line': 'a\nb'})
        self.assertEqual(pipeline.human('Use `Foo.bar` this way.'), 'Use  this way.')
        self.assertEqual(pipeline.definition_material({'human_name': 'zero', 'text': 'the additive identity'}),
                         {'name': 'zero', 'definition': 'the additive identity'})

    def test_prover_gap_prefixes(self):
        gaps = ['[结构] missing lemma', '[structural] missing condition', 'unclassified',
                '[细节] calculation', ' [DETAIL] verification ', dict(kind='detail', text='typed')]
        draft = pipeline.validate_answer('prover', dict(paper='draft', gaps=gaps))
        self.assertEqual(draft['gaps'], [
            dict(kind='structural', text='missing lemma'), dict(kind='structural', text='missing condition'),
            dict(kind='structural', text='unclassified'), dict(kind='detail', text='calculation'),
            dict(kind='detail', text='verification'), dict(kind='detail', text='typed')])

    def test_prover_retries_count_only_structural_gaps(self):
        first = ['[结构] missing lemma', '[结构] missing condition']
        detail = ['[detail] calculation', '[detail] verification', '[detail] derivation']
        cases = [(1, detail, 'editor'), (2, first[:1] + detail, 'split'),
                 (2, first, 'editor'), (3, first[:1], 'editor')]
        for inner, gaps, stage in cases:
            with self.subTest(inner=inner, gaps=gaps):
                unit = pipeline.Unit.__new__(pipeline.Unit)
                unit.args = Namespace(stage='full')
                plan = split()
                unit.state = dict(stage='prover', inner=inner, plan=plan, approved_plan=plan,
                                  structural_gaps=[model_client.normalize_gap(gap) for gap in first])
                draft = pipeline.validate_answer('prover', dict(paper='draft', gaps=gaps))
                with patch.object(unit, 'prover_payload', return_value={}), \
                     patch.object(unit, 'model', return_value=draft), patch.object(unit, 'checkpoint') as checkpoint:
                    unit.step()
                self.assertEqual(checkpoint.call_args.args, (stage,))
                self.assertEqual(checkpoint.call_args.kwargs['inner'], inner + int(stage == 'split'))

    def test_shared_claude_transport(self):
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
            run = Path(temp)
            unit = pipeline.Unit.__new__(pipeline.Unit)
            unit.run, unit.uid, unit.directory = run, 'U0', run
            unit.state = dict(stage='plan_review', serial=0, inner=1, lean=1, acknowledged=0, sessions={})
            unit.fixture, unit.args, unit.env = None, Namespace(lang='zh'), {}
            approve = dict(decision='approve', feedback='可以')
            context = dict(observation={'rows': {'4': 'original source'}}, original_proof='original source')

            def respond(command, **kwargs):
                trace = Path(command[command.index('-o') + 1])
                trace.touch()
                stdout = json.dumps(dict(type='result', result=json.dumps(next(answers)), session_id='claude-id'))
                return subprocess.CompletedProcess(command, 0, stdout=stdout, stderr='')

            answers = iter([{'nav': [['proof', 'T']]}, approve, approve, edit()])
            with patch.object(model_client, 'sandbox_path', return_value=run) as sandbox, \
                 patch.object(model_client, 'navigate', return_value={'output': 'source'}) as navigate, \
                 patch.object(model_client.subprocess, 'run', side_effect=respond) as cli:
                unit.model('plan_review', dict(plan=split(), coverage_notes={}, **context))
                unit.state['review_round'] = 1
                revised = dict(plan=split(precise_statement='revised'), coverage_notes={})
                unit.model('plan_review', revised)
                unit.state['stage'] = 'editor'
                unit.model('editor', dict(inner={'split': revised['plan']}, **context))
            calls = [call.args[0] for call in cli.call_args_list]
            self.assertTrue(all(call[call.index('--model') + 1] == model_client.MODELS['editor'] for call in calls))
            self.assertNotIn('--resume', calls[0])
            self.assertTrue(all(call[call.index('--resume') + 1] == 'claude-id' for call in calls[1:]))
            messages = [call.kwargs['input'] for call in cli.call_args_list]
            self.assertIn((BASE / 'prompts/plan_review.md').read_text(), messages[0])
            self.assertEqual(json.loads(messages[1].split('Inputs:\n')[1]), {'navigation_results': [{'output': 'source'}]})
            self.assertEqual(json.loads(messages[2].split('Inputs:\n')[1]), revised)
            self.assertIn((BASE / 'prompts/editor.md').read_text(), messages[3])
            self.assertEqual(json.loads(messages[3].split('Inputs:\n')[1])['original_proof'], 'original source')
            self.assertTrue(all(call.args == (run, 'U0', 'editor') for call in sandbox.call_args_list))
            navigate.assert_called_once()
            self.assertEqual(navigate.call_args.args[:4], ('plan_review', ['proof', 'T'], {}, None))
            self.assertEqual(unit.state['sessions'], {'editor': 'claude-id'})

    def test_plan_review_limit(self):
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
            run = Path(temp)
            unit = pipeline.Unit.__new__(pipeline.Unit)
            unit.run, unit.uid, unit.directory = run, 'U0', run / 'units/U0'
            unit.directory.mkdir(parents=True)
            unit.path = unit.directory / 'state.json'
            unit.state = dict(stage='split', serial=0, inner=1, lean=1, acknowledged=0, sessions={})
            unit.unit = {'importance': 5}
            unit.args = Namespace(crash_after=None)
            unit.fixture = {'U0:split:splitter': split(), 'U0:split:splitter:revision': split(),
                            'U0:plan_review:plan_review': [dict(decision='revise', feedback=f'fix {i}')
                                                           for i in range(1, 4)]}
            with patch.object(unit, 'observed', return_value={'rows': {'4': 'source'}}), \
                 patch.object(unit, 'review', side_effect=lambda candidate, _, **kw: (candidate, [])), \
                 patch.object(pipeline, 'related', return_value=([], {})):
                unit.run_unit()
            paused = pipeline.read(unit.path)
            self.assertEqual((paused['stage'], paused['resume_stage']), ('paused', 'split'))
            self.assertEqual((paused['plan_feedback'], paused['review_round']), ('fix 3', 3))
            self.assertEqual([row['kind'] for row in records(run / 'alarms.jsonl')].count('plan_review_limit'), 1)
            self.assertIn('P3 revise', inspect(run))
            self.assertFalse(any(e['stage'] == 'prover' for e in records(unit.directory / 'events.jsonl')))

    def test_pipeline(self):
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
            root = Path(temp)
            code_base = root / 'workspace'
            code_base.mkdir()
            subprocess.run(['git', 'init', '-q', code_base], check=True)
            subprocess.run(['git', '-C', code_base, '-c', 'user.name=Tests',
                            '-c', 'user.email=tests@localhost', 'commit', '--allow-empty', '-qm',
                            'fixture'], check=True)
            project = root / 'project'
            index = root / 'map'
            setup_map(index, project)
            real_project = source.PROJECT
            with patch.object(pipeline, 'BASE', code_base), patch.object(pipeline, 'INDEX', index), \
                 patch.object(pipeline, 'PROJECT', project), patch.object(source, 'PROJECT', project), \
                 patch.object(source, 'CACHE', root / 'checks.sqlite'), \
                 patch.object(nav, 'INDEX', index), patch.object(pipeline.pin, 'INDEX', index), \
                 patch.object(store, 'DB', root / 'dummy.sqlite'), \
                 patch.dict(os.environ, {'LEAN_PATH': str(project / '.lake/build/lib/lean')}), \
                 patch.object(model_client, 'call', side_effect=AssertionError('live call')), \
                 patch.object(lean_verify, 'PROJECT', real_project):
                self.addCleanup(source.source_lines.cache_clear)
                self.addCleanup(source.lean_metadata.cache_clear)
                with nav.open_map() as proof:
                    def skeleton(name):
                        return lean_verify.skeleton(proof.full_source(proof.resolve(name))[1], name)
                    root_skel, child_skel = skeleton('riemannHypothesis'), skeleton('Demo.child')
                    self.assertIn('namespace Demo', child_skel['text'])
                    self.assertIn('variable (α : Type u)', child_skel['text'])
                    self.assertIn('universe u', child_skel['text'])
                    self.assertIn('open Classical', child_skel['text'])
                    rejected = lean_verify.verify(root, root_skel['text'].replace('sorry', 'riemannHypothesis'),
                                                  root_skel, proof, 'riemannHypothesis', {'Demo.child'})
                    self.assertIn('riemannHypothesis', rejected['offending'], rejected)
                    bypassed = lean_verify.verify(root, root_skel['text'].replace('sorry', 'bridge'),
                                                  root_skel, proof, 'riemannHypothesis', {'Demo.child'})
                    # bridge is not in the plan and does not depend on the target: a plan gap, not an error.
                    self.assertEqual((bypassed['errors'], bypassed['offending']), ([], []), bypassed)
                    self.assertEqual([gap['name'] for gap in bypassed['plan_gaps']], ['bridge'])
                    self.assertEqual(bypassed['clean_declarations'], 1)
                    # ADDENDUM 4: the progress measure on a real compilation (lines mapped through GAP).
                    partial = lean_verify.verify(
                        root, root_skel['text'].replace('sorry', 'bridge')
                        + '\ntheorem v2_bad : 1 = 2 := rfl\n\ntheorem v2_open : 1 = 1 := by\n  sorry\n'
                        + '\ntheorem v2_ok : 2 = 2 := rfl\n',
                        root_skel, proof, 'riemannHypothesis', {'Demo.child'})
                    self.assertEqual((partial['clean_declarations'], partial['sorries']), (2, 1), partial)
                    self.assertIn('bridge', bypassed['plan_gaps'][0]['statement'])
                    unrelated = lean_verify.verify(root, child_skel['text'].replace('sorry', 'Demo.unrelated'),
                                                   child_skel, proof, 'Demo.child', set())
                    self.assertEqual([gap['name'] for gap in unrelated['plan_gaps']], ['Demo.unrelated'], unrelated)
                    upward = lean_verify.verify(root, child_skel['text'].replace('sorry', 'Demo.wrap'),
                                                child_skel, proof, 'Demo.child', set())
                    self.assertEqual(upward['offending'], ['Demo.wrap'], upward)
                    self.assertIn('Demo.wrap (depends on the target)', upward['errors'][0])
                    extra = lean_verify.verify(root, root_skel['text'] + '\naxiom unused : False\n',
                                              root_skel, proof, 'riemannHypothesis', {'Demo.child'})
                    self.assertIn('unused', extra['offending'], extra)
                child = dict(name='child', statement='辅助命题成立', precise_statement='对每个类型真命题成立',
                             role='给出辅助结论', importance=2)
                outer = dict(name='outer', destination='shell')
                wrapper = dict(name='wrap', destination='shell')
                child_row = dict(name='child', destination='child_unit', target='child')
                math_row = dict(name='math', destination='theorem_library')
                math_entry = dict(name='math', library='theorems', text='辅助结果成立')
                root_plan = split(children=[child], rows=[outer, wrapper, child_row, math_row],
                                  library=[math_entry], references=['math'])
                proposed = split(children=[child | dict(name='math', importance=3)], rows=[
                    outer, wrapper, dict(name='child', destination='theorem_library'),
                    dict(name='math', destination='child_unit', target='math')],
                    library=[math_entry | dict(name='child')])
                with nav.open_map() as proof:
                    shell = lean_verify.verify(root, root_skel['text'].replace('sorry', 'Demo.outer'),
                                               root_skel, proof, 'riemannHypothesis', {'Demo.outer'},
                                               shells={'Demo.outer'}, units={'Demo.child'})
                    self.assertIn('Demo.outer', shell['offending'])
                    library = lean_verify.verify(root, root_skel['text'].replace(
                        'sorry', 'by\n  have h : (#[] : Array Nat).Pairwise (fun _ _ => True) := Array.pairwise_empty\n'
                                 '  exact (fun _ => Demo.child Nat) h'),
                        root_skel, proof, 'riemannHypothesis', {'Demo.child'})
                    self.assertFalse(library['errors'], library)
                normalized, errors = pipeline.review_plan('riemannHypothesis', root_plan, 5)
                self.assertEqual(errors, [])
                self.assertEqual(normalized['children'][0]['name'], 'Demo.child')
                self.assertEqual(normalized['references'], ['Demo.math'])
                self.assertEqual(normalized['library'][0]['name'], 'Demo.math')
                self.assertTrue(any(row.get('target') == 'Demo.child' for row in normalized['rows']))
                for dropped in ('theorem_library', 'bookkeeping'):
                    invalid = root_plan | dict(rows=[outer | dict(destination=dropped), *root_plan['rows'][1:]])
                    self.assertTrue(any('must be shell' in error for error in
                                        pipeline.review_plan('riemannHypothesis', invalid, 5)[1]))
                with store.Store().connect() as db:
                    store.Store()._insert_unit(db, 'U0.8', ['Demo.unrelated'], 'active', {})
                    store.Store()._insert_unit(db, 'U0.9', ['Demo.child'], 'active', {})
                invalid = root_plan | dict(
                    core_idea='```lean\nexact True.intro\n```',
                    existing=[dict(name='unrelated', role='无关')],
                    library=[math_entry | dict(text=None), dict(name='bridge', library='bookkeeping', text=None)])
                invalid, errors = pipeline.review_plan('riemannHypothesis', invalid, 5)
                self.assertIn('Demo.unrelated', [x['name'] for x in invalid['existing']])
                for fragment in ('Lean source in a human-only field', 'Missing theorems text',
                                 'Missing bookkeeping text', 'Existing unit outside the strict dependency closure'):
                    self.assertTrue(any(fragment in error for error in errors), errors)
                self.assertTrue(any(row['destination'] == 'existing_unit' and row['target'] == 'Demo.child'
                                    for row in invalid['rows']), invalid)
                child_plan = split(rows=[dict(name='bridge', destination='bookkeeping')],
                                   library=[dict(name='bridge', library='bookkeeping', text='拆开结构')])
                # Distinct output in the second round confirms real program-detected progress.
                good = root_skel['text'].replace('sorry', 'And.left (And.intro (Demo.child Nat) Demo.math)')
                bad = root_skel['text'].replace('sorry', 'Demo.outer')
                wrong_type = root_skel['text'].replace(': True', ': True ∧ True').replace('sorry', '⟨.intro, .intro⟩')
                fidelity = lean_verify.fidelity_skeleton('True ∧ True', root_skel)['text']
                fidelity = fidelity[:fidelity.index('  first |')] + (
                    '  constructor\n  · exact fun h => h.1\n  · exact fun h => ⟨h, h⟩\n')
                final = edit(replacement=root_plan)
                revised = proposed | dict(core_idea='先得到辅助结论，再推出命题')
                gap_plan = revised | dict(children=[revised['children'][0] | dict(precise_statement='真命题成立')])
                approve = dict(decision='approve', feedback='可以')
                fixture = {'U0:split:splitter': [root_plan | {'rows': [outer, wrapper, child_row]}, gap_plan],
                           'U0:split:splitter:nav:0': {'nav': [
                               ['uses', 'riemannHypothesis'],
                               ['note', 'riemannHypothesis', 'Private navigation working note.']]},
                           'U0:split:splitter:retry': proposed,
                           'U0:split:splitter:revision': revised,
                           'U0:plan_review:plan_review': [dict(decision='revise', feedback='说明如何推出命题'),
                                                          approve, approve],
                           'U0:prover:prover': [dict(paper='由辅助结论可得。', gaps=['[结构] 补足条件', '[细节] 核对计算']),
                                                dict(paper='应用辅助结论。', gaps=[])],
                           'U0:editor:editor': final,
                           'U0:lean:lean_prover:nav:0': [
                               {'nav': [['check', bad], ['check', good], ['check', fidelity],
                                        ['check', root_skel['text']], ['check', wrong_type]]},
                               lean(good) | dict(fidelity=fidelity), lean(bad),
                               lean(bad + '\n-- fourth round\n')],
                           'U0:lean:lean_prover': [lean(root_skel['text']),
                                                  lean(good) | dict(fidelity=fidelity), lean(bad),
                                                  lean(bad + '\n-- fourth round\n')],
                           'U0:back:back_translation': dict(proposition='True ∧ True'),
                           'U0:lean_editor:editor': [edit(report_handled=False), edit(paper='新稿'),
                                                     edit(paper='更新稿'), edit(paper='应回退到已核验版本')],
                           'U0.1:split:splitter': child_plan,
                           'U0.1:plan_review:plan_review': approve,
                           'U0.1:prover:prover': dict(paper='直接得到。', gaps=[]),
                           'U0.1:editor:editor': edit(importance=2, precise_statement='对所有类型，真命题成立'),
                           'U0.1:lean:lean_prover': dict(
                               lean(child_skel['text'].replace('sorry', 'bridge')),
                               report=lean('')['report'] | dict(library_issues=['bridge'])),
                           'U0.1:back:back_translation': dict(proposition='∀ (_ : Type u), True'),
                           'U0.1:lean_editor:editor': edit(
                               importance=2, precise_statement='对所有类型，真命题成立',
                               library=[dict(name='bridge', library='bookkeeping', text='拆开结构', version=1)])}
                mock = root / 'fixture.json'
                mock.write_text(json.dumps(fixture))
                args = Namespace(run='test', stage='full', lang='zh', mock=mock, only='U0', parallel=2,
                                 max_units=None, resume_paused=False, crash_after='U0:prover',
                                 lean_rounds=True)  # the legacy loop; the one pass has its own test
                received = {}
                original_model = pipeline.Unit.model

                def record_model(unit, role, payload):
                    received.setdefault((unit.uid, role), []).append(payload)
                    return original_model(unit, role, payload)

                with patch.object(pipeline.Unit, 'model', record_model):
                    with self.assertRaisesRegex(RuntimeError, 'Simulated crash at U0:prover'):
                        pipeline.execute(args)
                run = code_base / 'runs/test'
                events = run / 'units/U0/events.jsonl'
                self.assertIn('prover', inspect(run))
                self.assertTrue(any(e['action'] == 'nav' and e['args'] == ['uses', 'riemannHypothesis']
                                    for e in records(events)))
                coverage_reports = [json.loads(p.read_text()) for p in (run / 'units/U0').glob('coverage-*.json')]
                self.assertTrue(any('Missing dependency: Demo.math' in r['errors'] for r in coverage_reports))
                self.assertTrue(any(not r['errors'] for r in coverage_reports))
                self.assertTrue(any(row['name'] == 'fact_iff' and row['destination'] == 'mathlib'
                                    for report in coverage_reports for row in report['rows']))
                with patch.object(pipeline.Unit, 'model', record_model):
                    args.crash_after = 'U0:editor'
                    with self.assertRaisesRegex(RuntimeError, 'Simulated crash at U0:editor'):
                        pipeline.execute(args)
                    screen = inspect(run)
                    self.assertIn('P1 revise | P2 approve | P3 approve', screen)
                    self.assertIn('I1 structural=1 detail=1 | I2 structural=0 detail=0', screen)
                    args.crash_after = None
                    args.only = None
                    pipeline.execute(args)
                _, _, revision_split, structural_split = received['U0', 'splitter']
                first_review, revised_review, re_review = received['U0', 'plan_review']
                self.assertEqual(revision_split['plan_feedback'], '说明如何推出命题')
                self.assertEqual(structural_split['structural_gaps'], [dict(kind='structural', text='补足条件')])
                for split_payload, review_payload in ((revision_split, first_review), (structural_split, revised_review)):
                    duplicates = split_payload['coverage_notes']['duplicate_notes']
                    self.assertEqual(duplicates, review_payload['coverage_notes']['duplicate_notes'])
                    self.assertTrue(any('Demo.math looks like U0 (riemannHypothesis)' in note for note in duplicates))
                self.assertEqual(first_review['observation']['rows']['4'], first_review['original_proof'])
                self.assertIn('Private navigation working note.', json.dumps(first_review['observation']))
                self.assertEqual(set(revised_review), {'plan', 'coverage_notes'})
                author_payload = received['U0', 'editor'][0]
                self.assertEqual(author_payload['original_proof'], first_review['original_proof'])
                self.assertIn('Private navigation working note.', json.dumps(author_payload['observation']))
                author = author_payload['inner']
                self.assertEqual(author['split'], re_review['plan'])
                self.assertTrue(re_review['coverage_notes']['near_identical_child'])
                self.assertEqual(author['detail_gaps'], [dict(kind='detail', text='核对计算')])
                self.assertEqual(author['proof'], {'paper': '应用辅助结论。'})
                prover_fields = {'statement', 'precise_statement', 'core_idea', 'proof_outline', 'child_statements',
                                 'citable_statements', 'library', 'definitions'}
                self.assertTrue(all(set(payload) == prover_fields for payload in received['U0', 'prover']))
                for role in ('prover', 'lean_prover', 'back_translation'):
                    payload = json.dumps(received['U0', role])
                    for hidden in ('Private navigation working note.', '[unit U0', '[draft child of U0', 'Possible duplicate'):
                        self.assertNotIn(hidden, payload)
                model_events = [e for e in records(events) if e['action'] == 'output']
                self.assertEqual([(e['round'], e['decision']) for e in model_events if e['role'] == 'plan_review'],
                                 [(1, 'revise'), (2, 'approve'), (3, 'approve')])
                self.assertEqual([(e['structural_gaps'], e['detail_gaps']) for e in model_events if e['role'] == 'prover'],
                                 [(1, 1), (0, 0)])
                self.assertFalse(any(e['kind'] == 'unchanged_output' and e['detail'] == 'plan_review'
                                     for e in records(run / 'alarms.jsonl')))
                for uid in ('U0', 'U0.1'):
                    self.assertEqual(store.Store().unit(uid)['status'], 'passed',
                                     (run / f'units/{uid}/state.json').read_text()[-4000:])
                self.assertEqual(store.Store().pending_sync('U0'), ['Demo.child'])
                self.assertIn('SYNC U0: Demo.child', inspect(run))
                self.assertEqual(sum(e['stage'] == 'arrive' and e['action'] == 'stage' for e in records(events)), 1)
                manifest = json.loads((run / 'manifest.json').read_text())
                self.assertIn('plan_review', manifest['stages'])
                self.assertEqual(manifest['prompt_hashes']['plan_review.md'],
                                 pipeline.digest(BASE / 'prompts/plan_review.md'))
                self.assertEqual([p['name'] for p in manifest['pin_log']], ['Demo.child'])
                self.assertEqual(manifest['library_versions']['bookkeeping']['bridge'], 2)
                self.assertEqual([entry['status'] for entry in store.Store().history('bridge')],
                                 ['needs_review', 'final'])
                self.assertEqual(manifest['sync_needed'], {'U0': ['Demo.child']})
                self.assertEqual(manifest['efforts'], model_client.EFFORTS)
                self.assertEqual(store.Store().unit('U0')['paper_proof'], final['paper'])
                self.assertEqual((run / 'units/U0/reconstructed.lean').read_text(), good)
                self.assertEqual((run / 'units/U0/fidelity.lean').read_text(), fidelity)
                self.assertEqual(len(list((run / 'units/U0').glob('call-*-back_translation-*.json'))), 1)
                checked = next(rows for file in (run / 'units/U0').glob('nav-*.json')
                               if (rows := json.loads(file.read_text()))[0]['args'] == ['check'])
                self.assertIn('Demo.outer', checked[0]['output']['offending'])
                self.assertFalse(checked[1]['output']['errors'])
                self.assertFalse(checked[2]['output']['errors'])
                self.assertTrue(checked[3]['output']['goals'])
                self.assertIn('RECONSTRUCTION_TYPE_MISMATCH', checked[4]['output']['errors'])
                self.assertEqual({e['stage'] for e in records(events) if e['action'] == 'stage'},
                                 {'arrive', 'split', 'coverage', 'prover', 'editor', 'lean',
                                  'plan_review', 'back', 'verify', 'lean_editor', 'close'})
                self.assertIn(1, [e['sorries'] for e in records(events) if e['action'] == 'compile'])
                first_report = json.loads((run / 'units/U0/lean-report-1.json').read_text())
                self.assertTrue(any('⊢ True' in goal for goal in first_report['goals']), first_report)
                duplicate = root / 'top24' / 'forbidden.json'
                with self.assertRaisesRegex(ValueError, 'Forbidden input path'):
                    pipeline.scan([duplicate])
                result = subprocess.run(['python3', '-B', str(BASE / 'py/pipeline.py'),
                                         'never-started', '--mock', str(duplicate)],
                                        capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Forbidden input path', result.stderr)
                for old_stages in (None, sorted(pipeline.STAGES - {'plan_review'})):
                    old_manifest = manifest.copy()
                    if old_stages is None:
                        old_manifest.pop('stages')
                    else:
                        old_manifest['stages'] = old_stages
                    pipeline.save(run / 'manifest.json', old_manifest)
                    with self.assertRaisesRegex(ValueError, 'original pipeline stage set'):
                        pipeline.execute(args)
                print('Mock pipeline revised and approved the plan, routed gaps, re-reviewed, and passed Lean and fidelity')

    def test_skeleton_pipeline(self):
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
            root = Path(temp)
            project, index = root / 'project', root / 'map'
            setup_map(index, project)
            with sqlite3.connect(index / 'index.sqlite') as db:
                for table in ('raw_unit', 'unit'):
                    db.execute(f'INSERT INTO {table} VALUES (?,?,?,?,?,?)', (6, 0, 1, 1, 'unit', '[6]'))
                db.execute('INSERT INTO dom VALUES (6,NULL,3,1,1,1,6)')
                db.execute('INSERT INTO membership VALUES (6,6)')
            root_plan = split(
                children=[dict(name=name, statement='辅助命题', precise_statement='真命题成立',
                               role='用于推出结论', importance=grade)
                          for name, grade in [('Demo.child', 3), ('Demo.math', 2)]],
                rows=[dict(name=name, destination='shell') for name in ('Demo.outer', 'Demo.wrap')] +
                     [dict(name=name, destination='child_unit', target=name)
                      for name in ('Demo.child', 'Demo.math')],
                library=[dict(name='bridge', library='bookkeeping', text='拆开结构')])
            approved = dict(decision='approve', feedback='覆盖完整')
            mock = root / 'fixture.json'
            mock.write_text(json.dumps({
                'U0:split:splitter': [root_plan, root_plan | dict(core_idea='合并两个辅助结论')],
                'U0:plan_review:plan_review': approved,
                'U0:prover:prover': [dict(paper='初稿。', gaps=['[结构] 补足条件', '[细节] 核对计算']),
                                     dict(paper='两条结论给出所需条件。', gaps=[])],
                'U0.1:split:splitter': split(rows=[dict(name='bridge', destination='bookkeeping')]),
                'U0.1:plan_review:plan_review': approved,
                'U0.1:prover:prover': dict(paper='第一条。', gaps=[]),
                'U0.2:split:splitter': split(),
                'U0.2:plan_review:plan_review': approved,
                'U0.2:prover:prover': dict(paper='第二条。', gaps=[]),
                'U0:editor:editor': edit(library=[
                    dict(name='bridge', library='bookkeeping', text='拆开结构', version=1)]),
                'U0:back:back_translation': dict(proposition='True'),
                'U0:lean:lean_prover': lean('reconstruction'),
                'U0:lean_editor:editor': edit(library=[
                    dict(name='bridge', library='bookkeeping', text='拆开结构', version=1)]),
            }))
            args = Namespace(run='test', lang='zh', mock=mock, only='U0', parallel=2,
                             max_units=None, resume_paused=False, crash_after='U0:prover')
            denied = AssertionError('Lean or a live model was called in skeleton mode')
            with patch.object(pipeline, 'BASE', root), patch.object(pipeline, 'INDEX', index), \
                 patch.object(pipeline, 'PROJECT', project), patch.object(source, 'PROJECT', project), \
                 patch.object(nav, 'INDEX', index), patch.object(pipeline.pin, 'INDEX', index), \
                 patch.object(store, 'DB', root / 'unused.sqlite'), \
                 patch.object(pipeline.subprocess, 'check_output', return_value='fixture'), \
                 patch.object(lean_verify, 'compile_file', side_effect=denied), \
                 patch.object(lean_verify, 'skeleton', side_effect=denied), \
                 patch.object(nav, 'mathlib_check', side_effect=denied), \
                 patch.object(pipeline, 'mathlib_check', side_effect=denied), \
                 patch.object(model_client, 'call', side_effect=denied):
                self.addCleanup(source.source_lines.cache_clear)
                self.addCleanup(source.lean_metadata.cache_clear)
                with self.assertRaisesRegex(RuntimeError, 'Simulated crash at U0:prover'):
                    pipeline.execute(args)
                run = root / 'runs/test'
                state_path = run / 'units/U0/state.json'
                self.assertEqual(pipeline.read(state_path)['stage'], 'prover')
                self.assertEqual(pipeline.queue(run, None), ['U0'])
                self.assertEqual(pipeline.read(run / 'manifest.json')['stage'], 'skeleton')
                args.crash_after = None

                checkpoint = pipeline.Unit.checkpoint

                def interrupt_close(unit, stage, **fields):
                    if stage == 'done':
                        raise RuntimeError('Simulated crash after pin transaction')
                    checkpoint(unit, stage, **fields)

                with patch.object(pipeline.Unit, 'checkpoint', interrupt_close):
                    with self.assertRaisesRegex(RuntimeError, 'Simulated crash after pin transaction'):
                        pipeline.execute(args)
                repo = store.Store()
                self.assertEqual(repo.unit('U0')['status'], 'skeleton')
                self.assertEqual(pipeline.read(state_path)['stage'], 'close')
                self.assertEqual(pipeline.queue(run, None), ['U0', 'U0.1', 'U0.2'])
                pipeline.execute(args)
                self.assertEqual(pipeline.queue(run, None), ['U0.1', 'U0.2'])
                record = repo.unit('U0')
                self.assertEqual(record['core_idea'], '合并两个辅助结论')
                self.assertEqual(record['prover_paper'], '两条结论给出所需条件。')
                self.assertEqual(record['gaps'], [dict(kind='structural', text='补足条件'),
                                                  dict(kind='detail', text='核对计算')])
                self.assertEqual(record['plan_review_history'], [dict(round=i, **approved) for i in (1, 2)])
                self.assertEqual([child['name'] for child in record['children']], ['Demo.child', 'Demo.math'])
                self.assertEqual(record['rows'], record['coverage'])
                self.assertEqual(record['existing'], [])
                self.assertEqual(record['references'], ['bridge'])
                self.assertEqual(record['library'], root_plan['library'])
                self.assertEqual([entry['status'] for entry in repo.history('bridge')], ['draft'])
                for uid, name in zip(('U0.1', 'U0.2'), ('Demo.child', 'Demo.math')):
                    child = repo.unit(uid)
                    self.assertEqual((child['status'], child['module']), ('active', name))
                manifest = pipeline.read(run / 'manifest.json')
                self.assertEqual({pin['name'] for pin in manifest['pin_log']}, {'Demo.child', 'Demo.math'})
                self.assertIn('done (skeleton)', inspect(run))
                self.assertFalse(list((run / 'units').rglob('*.lean')))
                self.assertFalse(list((run / 'units').rglob('paper.md')))
                args.only = None
                pipeline.execute(args)
                self.assertEqual(pipeline.queue(run, None), [])
                self.assertEqual([repo.unit(uid)['status'] for uid in ('U0.1', 'U0.2')], ['skeleton'] * 2)
                events = [event for path in (run / 'units').glob('*/events.jsonl') for event in records(path)]
                self.assertEqual({e['role'] for e in events if e['action'] == 'output'},
                                 {'splitter', 'plan_review', 'prover'})
                self.assertFalse(any(e['action'].startswith('compile') for e in events))
                self.assertEqual(sum(e['action'] == 'stage' and e['stage'] == 'arrive' for e in events), 3)
                with self.assertRaisesRegex(ValueError, 'original --stage mode'):
                    pipeline.execute(Namespace(**(vars(args) | {'stage': 'full'})))

                write_args = Namespace(**(vars(args) | {'stage': 'write', 'only': 'U0'}))
                with repo.connect() as db:
                    repo.update_unit('U0.1', db=db, known_verification={})
                    db.execute("UPDATE units SET status='known_confirmed' WHERE id='U0.1'")
                pipeline.manifest(run, write_args)
                before = repo.unit('U0')
                self.assertEqual(pipeline.queue(run, None), ['U0', 'U0.2'])
                self.assertEqual(pipeline.queue(run, 'U0.1'), [])
                map_hash = pipeline.digest(run / 'map/index.sqlite')
                event_count = len(records(state_path.with_name('events.jsonl')))
                generated = dict(text='import Fixture\n\n', fidelity_scope='', original='riemannHypothesis',
                                 reconstructed_name='riemannHypothesis_rec', closing='')
                result = dict(compiled=True, errors=[], sorries=0, goals=[], offending=[])
                payloads = {}
                model = pipeline.Unit.model

                def capture(unit, role, payload):
                    payloads[unit.state['stage']] = payload
                    return model(unit, role, payload)

                tools = patch.object(lean_verify, 'standard_tools', return_value=(1, [], []))  # no Lean here
                tools.start()
                self.addCleanup(tools.stop)
                elaborate = patch.object(lean_verify, 'check_proposition', return_value=dict(errors=[]))
                elaborate.start()
                self.addCleanup(elaborate.stop)
                with patch.object(lean_verify, 'skeleton', return_value=generated), \
                     patch.object(lean_verify, 'verify', return_value=result) as verify, \
                     patch.object(nav, 'mathlib_check', return_value={}), \
                     patch.object(pipeline.Unit, 'model', capture), \
                     patch.object(pipeline.Unit, 'checkpoint', interrupt_close):
                    with self.assertRaisesRegex(RuntimeError, 'Simulated crash after pin transaction'):
                        pipeline.execute(write_args)
                self.assertEqual(repo.unit('U0')['status'], 'passed')
                self.assertEqual(pipeline.queue(run, 'U0'), ['U0'])
                pipeline.execute(write_args)
                self.assertEqual(pipeline.queue(run, None), ['U0.2'])
                after = repo.unit('U0')
                for field in ('statement', 'precise_statement', 'core_idea', 'proof_outline',
                              'children', 'existing', 'used_units', 'references', 'coverage', 'library',
                              'prover_paper', 'gaps', 'plan_review_history'):
                    self.assertEqual(after[field], before[field], field)
                self.assertTrue(after['lean_report']['passed'])
                self.assertEqual(after['paper_proof'], edit()['paper'])
                self.assertEqual(pipeline.digest(run / 'map/index.sqlite'), map_hash)
                self.assertEqual([entry['status'] for entry in repo.history('bridge')], ['draft', 'final'])
                self.assertEqual(payloads['editor']['inner']['proof']['paper'], before['prover_paper'])
                self.assertEqual(payloads['editor']['inner']['detail_gaps'], [before['gaps'][1]])
                self.assertIn('Demo.child', [item['name'] for item in payloads['lean']['dependencies']])
                self.assertNotIn('lean_statements', payloads['lean'])
                self.assertEqual(verify.call_args.kwargs['units'], {'Demo.child', 'Demo.math'})
                self.assertTrue(all(event['stage'] not in {'arrive', 'split', 'plan_review', 'prover'}
                                    for event in records(state_path.with_name('events.jsonl'))[event_count:]))
                print('Mock skeleton resumed, pinned two children, and completed them with two queue slots')

    def test_skeleton_pauses_with_unresolved_structural_gaps(self):
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
            unit = pipeline.Unit.__new__(pipeline.Unit)
            unit.run = Path(temp)
            unit.directory = unit.run / 'units/U0'
            unit.directory.mkdir(parents=True)
            unit.path = unit.directory / 'state.json'
            unit.uid, unit.args = 'U0', Namespace(stage='skeleton')
            plan = split()
            gap = dict(kind='structural', text='Missing condition')
            unit.state = dict(stage='prover', inner=2, serial=2, plan=plan, approved_plan=plan,
                              structural_gaps=[gap])
            with patch.object(unit, 'prover_payload', return_value={}), \
                 patch.object(unit, 'model', return_value=dict(paper='Draft', gaps=[gap])):
                unit.step()
            state = pipeline.read(unit.path)
            self.assertEqual((state['stage'], state['resume_stage'], state['inner']), ('paused', 'split', 1))
            self.assertEqual(state['structural_gaps'], [gap])
            self.assertEqual(state['gaps'], [gap])
            self.assertEqual(records(unit.run / 'alarms.jsonl')[0]['kind'], 'structural_gap_limit')

    def test_monitor(self):
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
            run = Path(temp)
            directory = run / 'units/U0'
            directory.mkdir(parents=True)
            (run / 'pid').write_text(str(os.getpid()))
            path = directory / 'events.jsonl'
            now = datetime.now(timezone.utc)
            old = (now - timedelta(minutes=21)).isoformat()

            def event(action, round_=1, **data):
                append(path, dict(time=old, role='lean_prover', stage='lean',
                                  round=round_, action=action, summary='test', tokens={}, **data))

            for _ in range(3):
                event('nav', args=['stmt', 'X'])
            for i in (1, 2):
                event('compile', i, signature='same error', errors=1, sorries=2)
                event('output', i, digest='same output', gaps=1)
            trace = run / 'read-trace.log'
            block = BASE / 'data/map/index.sqlite'
            trace.write_text(
                f'101 openat(AT_FDCWD, "{block}", O_RDONLY|O_CLOEXEC) = 3\n'
                f'101 openat(AT_FDCWD, "{directory / "allowed"}", O_RDONLY) = 4\n')
            self.assertEqual(list(model_client.corpus_reads(trace, directory)), [str(block.resolve())])
            event('outside_read', path=str(block))
            screen = inspect(run, now)
            self.assertIn('U0', screen)
            self.assertIn('L2 errors=1 sorries=2', screen)
            expected = {'repeated_nav', 'repeated_lean_error', 'silent', 'unchanged_output', 'outside_read'}
            self.assertEqual({row['kind'] for row in records(run / 'alarms.jsonl')}, expected)
            self.assertEqual(inspect(run, now), screen)
            self.assertEqual(len(records(run / 'alarms.jsonl')), 5)
            unit = pipeline.Unit.__new__(pipeline.Unit)
            unit.run, unit.uid, unit.directory = run, 'U0', directory
            unit.path = directory / 'state.json'
            unit.state = dict(stage='lean', lean=2, inner=1, acknowledged=0)
            self.assertTrue(unit.pause_if_needed())
            self.assertEqual(json.loads(unit.path.read_text())['resume_stage'], 'lean')
            print('Monitor raised all five alarms once and unit auto-paused')

    def test_monitor_scopes_and_output_clock(self):
        with tempfile.TemporaryDirectory(dir=BASE / 'tests') as temp:
            run = Path(temp)
            directory = run / 'units/U0'
            directory.mkdir(parents=True)
            (run / 'pid').write_text(str(os.getpid()))
            path = directory / 'events.jsonl'
            now = datetime.now(timezone.utc)

            def event(action, role, round_, minutes, **data):
                append(path, dict(time=(now - timedelta(minutes=minutes)).isoformat(), action=action,
                                  stage='lean_editor', role=role, round=round_, **data))
            event('nav', 'editor', 1, 80, args=['stmt', 'X'])
            event('nav', 'splitter', 1, 80, args=['stmt', 'X'])
            event('nav', 'editor', 2, 80, args=['stmt', 'Y'])
            event('output', 'editor', 1, 79, digest='confirmed')
            event('call_start', 'editor', 2, 60)
            event('retry', 'program', 2, 1)
            self.assertIn('0 alarms', inspect(run, now))
            now += timedelta(seconds=1)
            self.assertIn('silent', inspect(run, now))
            event('call_end', 'editor', 2, 0)
            event('output', 'editor', 2, 0, digest='confirmed', successful_reconfirmation=True)
            self.assertNotIn('repeated_nav', inspect(run, now))
            event('nav', 'editor', 2, 0, args=['stmt', 'X'])
            self.assertIn('repeated_nav', inspect(run, now))
            self.assertEqual({row['kind'] for row in records(run / 'alarms.jsonl')}, {'repeated_nav', 'silent'})


if __name__ == '__main__':
    unittest.main(verbosity=2)
