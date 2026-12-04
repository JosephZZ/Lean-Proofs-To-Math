import heapq
import json
import os
from pathlib import Path
import random
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import nav
import pin
import source
import store
from coverage import check
from obs import observation
from rebuild import BASE, INDEX, hashes


def command(*args, index=INDEX):
    runner = ('import nav,store; from pathlib import Path; '
              f'nav.INDEX=Path({str(index)!r}); store.DB=Path({str(store.DB)!r}); nav.main()')
    return subprocess.run([sys.executable, '-B', '-c', runner, *args],
                          cwd=BASE / 'py', capture_output=True)


class Infrastructure(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=BASE / 'tests')
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.addCleanup(patch.stopall)
        patch.object(store, 'DB', self.temp / 'store.sqlite').start()

    def test_1_index(self):
        with sqlite3.connect((INDEX / 'index.sqlite').as_uri() + '?mode=ro', uri=True) as db:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertTrue({'anchor', 'explanation', 'pin'}.isdisjoint(tables))
            self.assertEqual(db.execute('SELECT count(*) FROM forced_exit').fetchone()[0], 0)
            actual = hashes(db)
            self.assertEqual(actual, json.loads((BASE.parent / 'mapv2/hashes.json').read_text()))
        pattern = re.compile(r'(?:top24|run2[5-8]|tree\w*|navsteps|hyplib|gloss\w*|rhmap_pinned|'
                             r'kexit_pinned|todo_\w+|grades_all|suff\w*|decomp\w*)[/\\]|'
                             r'glossary[^\s]*\.json|pins\.log|\b(?:FROM|INTO)\s+(?:anchor|explanation|pin)\b',
                             re.I)
        for script in (BASE / 'py').glob('*.py'):
            self.assertIsNone(pattern.search(script.read_text()), script)
        self.assertNotIn(b' node ', command('--help').stdout)
        print(f'clean index digests: {actual}', flush=True)

    def test_2_full_source_and_mathlib(self):
        # File size bounds all its declarations. Search until no remaining file
        # can contain a proof longer than the third-largest candidate.
        root = source.PROJECT / 'src'
        files = sorted(((p.stat().st_size, p) for p in root.rglob('*.lean')), reverse=True)
        longest = []
        with nav.open_map() as proof:
            for size, file in files:
                if len(longest) == 3 and size < longest[0][0]:
                    break
                relative = str(file.relative_to(root))
                try:
                    metadata = source.lean_metadata(relative)
                except FileNotFoundError:
                    continue
                data = file.read_bytes()
                lines = data.splitlines(keepends=True)
                offsets = [0]
                for line in lines:
                    offsets.append(offsets[-1] + len(line))

                def byte_column(line, col):
                    return len(lines[line].decode().encode('utf-16-le')[:2 * col]
                               .decode('utf-16-le').encode())

                for raw, span in metadata['decls'].items():
                    start, col, end, last = span[:4]
                    if len(longest) == 3 and offsets[end + 1] - offsets[start] < longest[0][0]:
                        continue
                    candidates = proof.query(
                        "SELECT name FROM decl WHERE short=? AND file=? AND kind='thm' AND project=1",
                        raw.rsplit('.', 1)[-1], relative).fetchall()
                    for name, in candidates:
                        try:
                            _, item = proof.full_source(proof.resolve(name))
                        except ValueError:
                            continue
                        if item.span != span[:4] or not item.separator:
                            continue
                        begin = offsets[start] + byte_column(start, col)
                        finish = offsets[end] + byte_column(end, last)
                        part = data[begin:finish]
                        size = len(item.text[item.separator.end():].encode())
                        if (size, name, part) not in longest:
                            heapq.heappush(longest, (size, name, part))
                        if len(longest) > 3:
                            heapq.heappop(longest)
        self.assertEqual(len(longest), 3)
        for size, name, expected in sorted(longest, reverse=True):
            result = command('proof', name, '--role', 'splitter')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, expected)
            print(f'byte-identical declaration ({size} proof bytes, {len(expected)} total): {name}', flush=True)
        denied = command('proof', 'riemannHypothesis', '--role', 'lean_prover', '--forbid', 'riemannHypothesis')
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn(b'REFUSED', denied.stderr)
        self.assertEqual(denied.stdout, b'')
        blocked_provider = command('providers', 'rhOfAll', '--role', 'lean_prover')
        self.assertIn(b'REFUSED', blocked_provider.stderr)
        self.assertEqual(command('proof', 'riemannHypothesis', '--role', 'lean_prover').stdout, b'')
        blocked = command('proof', 'riemannHypothesis', '--role', 'lean_prover', '--forbid', 'rhOfAll')
        self.assertIn(b'REFUSED', blocked.stderr)
        # Fixed seed and explicit Mathlib declarations keep the sample reproducible.
        population = ['Real.exp_add', 'Real.log_mul', 'Real.sin_add', 'Complex.exp_add',
                      'Finset.sum_add_distrib', 'Set.ext', 'Filter.Eventually.mono', 'ENNReal.toReal_mul']
        names = random.Random(29).sample(population, 5)
        with patch.object(source, 'CACHE', self.temp / 'checks.sqlite'):
            statements = source.mathlib_check(names)
            self.assertEqual(set(statements), set(names))
            with patch.object(source.subprocess, 'run', side_effect=AssertionError('cache missed')):
                self.assertEqual(source.mathlib_check(names), statements)
        print(f'lean_prover refused; five Mathlib statements batched and cached: {names}', flush=True)

    def test_3_store(self):
        db = store.Store()
        db.add_unit('U0.1', ['rhOfAll'], statement='子单元')
        db.add_unit('U0.1.1', ['helper'])
        self.assertEqual(db.unit('U0.1')['theorems'], ['rhOfAll'])
        self.assertTrue(set(store.FIELDS) <= db.unit('U0.1').keys())
        with self.assertRaisesRegex(ValueError, 'cycle'):
            db.add_edge('U0.1.1', 'U0')
        self.assertEqual(db.write('theorems', 'aux', 'U0.1', '草稿'), 1)
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            db.write('definitions', 'aux', 'U0', None)
        self.assertEqual(db.update('theorems', 'aux', 'U0', '结论',
                                   expected_version=1, status='final'), 2)
        with self.assertRaisesRegex(ValueError, 'version mismatch'):
            db.update('theorems', 'aux', 'U0', '旧版本', expected_version=1)
        self.assertEqual([row['status'] for row in db.history('aux')], ['draft', 'final'])
        db.write('definitions', 'object', 'U0', None)
        db.write('bookkeeping', 'cast', 'U0', '类型转换')
        db.update_unit('U0', references=['aux'])
        db.update('theorems', 'aux', 'U0.1', '待复核', expected_version=2, status='needs_review')
        with self.assertRaisesRegex(ValueError, 'owns the review'):
            db.update('theorems', 'aux', 'U0', '未审核', expected_version=3, status='final')
        db.update('theorems', 'aux', 'U0.1', '已审核', expected_version=3, status='final')
        self.assertEqual(db.pending_sync('U0'), ['aux'])
        with self.assertRaisesRegex(ValueError, 'one Lean theorem'):
            db.add_unit('U0.3', ['one', 'two'])
        print('three libraries and version history verified; duplicates and cycle rejected', flush=True)

    def test_4_annotation(self):
        db = store.Store()
        db.write('theorems', 'rhOfAll', 'U0', '同一条中文注释', status='final')
        for action, name in [('uses', 'riemannHypothesis'), ('unit', 'riemannHypothesis'),
                             ('find', 'rhOfAll'), ('lib', 'rhOfAll')]:
            result = command(action, name)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('同一条中文注释'.encode(), result.stdout)
        with db.connect() as sql:
            self.assertEqual(db.annotate('unknown', sql)['annotation'], '未翻译')
        print('uses, unit and find returned the same library annotation', flush=True)

    def test_5_observation(self):
        cache = self.temp / 'dependency-statistics'
        db = store.Store()
        db.write('theorems', 'rhOfAll', 'U0', '同一条中文注释')
        result = observation('U0', stats_cache=cache, allow_lean=False)
        rows = result['rows']
        self.assertEqual(len(rows), 10)
        stats = rows['10'].splitlines()
        self.assertLessEqual(len(stats), 40)
        exclusive = stats.index('Exclusive size')
        prefix = [row.split(' | ')[:2] for row in stats[3:exclusive]]
        self.assertEqual(prefix[:4], [
            ['riemannHypothesis', 'rhOfAll'],
            ['rhOfAll', 'Formalism.VW.rh_of_every'],
            ['rhOfAll', 'allChi'],
            ['allChi', 'UpperTheory.FinalTheorems.everyCharacter'],
        ])
        self.assertTrue(stats[3].endswith(' | 同一条中文注释 riemannHypothesis [unit U0 established]'))
        self.assertTrue(stats[4].endswith(' | 未翻译'))
        largest = [row.split(' | ') for row in stats[exclusive + 2:]]
        self.assertEqual(len(largest), 15)
        self.assertEqual([int(row[4]) for row in largest],
                         sorted((int(row[4]) for row in largest), reverse=True))
        with patch('dependency_stats.summarize', side_effect=AssertionError('U0 was recomputed')):
            self.assertEqual(observation('U0', stats_cache=cache, allow_lean=False)['rows']['10'], rows['10'])
        self.assertIsNone(rows['1'])
        self.assertEqual((result['statement'], result['importance']), ('The Riemann Hypothesis holds.', 5))
        with nav.open_map() as proof:
            self.assertEqual(len(rows['6']), len(proof.neighbors(proof.resolve('riemannHypothesis'))))
            for name, _, _, _, _, fan_in, _ in largest:
                self.assertEqual(int(fan_in), len(proof.neighbors(proof.resolve(name), reverse=True)))
        raw = (source.PROJECT / 'src/Main.lean').read_bytes().splitlines()[3]
        self.assertEqual(rows['4'].encode(), raw)
        print(f'U0 has {len(rows)} rows, {len(rows["6"])} direct dependency and exact source', flush=True)
        self.assertTrue(rows['2']['text'].endswith(':='))
        self.assertEqual(rows['9'].encode(), (BASE.parent / 'author_note.txt').read_bytes())
        db.update_unit('U0', core_idea='根思路')
        db.add_unit('U0.1', ['rhOfAll'], statement='子命题', core_idea='子思路')
        db.add_unit('U0.1.1', ['AnalyticReference.An.pshAt0_logdet'], statement='当前命题', parent_role='作用')
        db.add_unit('U0.1.2', ['BaseChangeColon.BC.bc_all'], statement='同级命题')
        db.add_edge('U0.1.2', 'U0.1.1', role='另一个作用')
        nested = observation('U0.1.1', stats_cache=cache)['rows']
        self.assertEqual(nested['1']['parent_role'], '作用')
        self.assertEqual([item['core_idea'] for item in nested['8']['ancestors']], ['根思路', '子思路'])
        self.assertEqual(nested['8']['siblings'], [{'id': 'U0.1.2', 'statement': '同级命题'}])
        self.assertEqual(nested['8']['other_users'],
                         [{'id': 'U0.1.2', 'statement': '同级命题', 'role': '另一个作用'}])

    def test_6_coverage(self):
        row = dict(name='rhOfAll', destination='child_unit', target='rhOfAll')
        with nav.open_map() as proof:
            def check_root(rows, children):
                return check(proof, 'riemannHypothesis', dict(rows=rows, children=children))['errors']
            self.assertEqual(check_root([row], ['rhOfAll']), [])
            self.assertIn('Missing dependency: rhOfAll', check_root([], ['rhOfAll']))
            self.assertIn('Duplicate dependency: rhOfAll', check_root([row, row], ['rhOfAll']))
            for extra in ('LFunction_eq_zero_re', 'riemannHypothesis'):
                self.assertTrue(any('outside the strict dependency closure' in error
                                    for error in check_root([row], ['rhOfAll', extra])))
            self.assertTrue(check_root([row], ['rhOfAll', 'DefinitelyUnknown']))
            nested_child = 'AnalyticReference.An.pshAt0_logdet'
            bypass = check_root([row | dict(target=nested_child)], [nested_child])
            self.assertTrue(any('bypasses' in error for error in bypass))
            large_lemma = check(proof, 'riemannHypothesis',
                                {'rows': [row | dict(destination='theorem_library')]},
                                review_lines=0)
            self.assertEqual(large_lemma['rows'][0]['status'], 'needs_review')
            deps = proof.direct(proof.resolve('AnalyticReference.An.pshAt0_logdet'))
            definitions = {item['name'] for item in deps if item['kind'] in nav.DEFINITIONS}
            self.assertTrue(definitions)
            outcome = check(proof, 'AnalyticReference.An.pshAt0_logdet', {'rows': []})
            self.assertEqual({row['name'] for row in outcome['rows'] if row['automatic']}, definitions)
        print('coverage flagged missing, duplicate and out-of-closure rows; definitions auto-assigned', flush=True)

    def test_7_pin(self):
        test_index = self.temp / 'map'
        test_index.mkdir()
        shutil.copyfile(INDEX / 'index.sqlite', test_index / 'index.sqlite')
        os.link(INDEX / 'uses.bin', test_index / 'uses.bin')
        target = 'AnalyticReference.An.pshAt0_logdet'
        db = store.Store()
        db.add_unit('U0.1', [target])
        db.add_unit('U0.2', [target])
        self.assertEqual(db.unit('U0.1')['status'], 'draft')
        with patch.object(pin, 'INDEX', test_index), patch.object(nav, 'INDEX', test_index):
            events = pin.close_parent('U0', 'passed')
            self.assertEqual(pin.close_parent('U0', 'passed'), [])
            self.assertEqual(len(events), 1)
            event = events[0]
            self.assertGreater(event['updated_modules'], 0)
            self.assertEqual((event['caller'], event['caller_unit']), ('riemannHypothesis', 'U0'))
            unit = db.unit('U0.1')
            self.assertEqual(unit['status'], 'active')
            self.assertEqual(unit['module'], target)
            self.assertEqual(db.unit('U0.2')['status'], 'draft')
            self.assertEqual(db.unit('U0')['used_units'], ['U0.1'])
            # Run the actual CLI against the isolated index.
            result = command('unit', unit['module'], index=test_index)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(target, {row['name'] for row in json.loads(result.stdout)['exits']})
            with nav.open_map() as proof:
                dbmap = proof.db
                dbmap.execute('ATTACH DATABASE ? AS original',
                              ((INDEX / 'index.sqlite').as_uri() + '?mode=ro',))
                scope_label = event['scope']
                scope = -int(scope_label.split(':')[1]) if scope_label.startswith('bucket:') else proof.resolve(scope_label)
                count, changes = dbmap.execute('''
                    WITH RECURSIVE branch(id) AS (
                        SELECT ? UNION ALL SELECT u.id FROM original.unit u JOIN branch b ON u.parent=b.id)
                    SELECT count(*),sum(CASE WHEN a.id IS NULL OR
                        (a.parent,a.lines,a.own,a.kind,a.exits) IS NOT (b.parent,b.lines,b.own,b.kind,b.exits)
                        THEN 1 ELSE 0 END)
                    FROM original.unit b LEFT JOIN main.unit a USING(id)
                    WHERE b.id NOT IN (SELECT id FROM branch)
                ''', (scope,)).fetchone()
                self.assertGreater(count, 0)
                self.assertEqual(changes, 0)
                self.assertEqual(dbmap.execute('SELECT caller FROM forced_exit').fetchall(),
                                 [('riemannHypothesis',)])
            print(f'pin rebuilt {event["updated_modules"]} modules; {count} outside modules retained IDs', flush=True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
