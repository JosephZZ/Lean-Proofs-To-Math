"""Lean whitelist: (a) allowed, (b) plan gaps, (c) forbidden — on a small fake dependency map."""
import sqlite3
import unittest

import lean_verify
import nav

# id, name, kind, project, file, line
DECLS = [
    (0, 'T', 'thm', 1, 'A.lean', 50),
    (1, 'Plan.lemma', 'thm', 1, 'A.lean', 10),
    (2, 'Gap.lemma', 'thm', 1, 'B.lean', 5),
    (3, 'After.T', 'thm', 1, 'C.lean', 7),
    (4, 'S', 'ind', 1, 'A.lean', 3),
    (5, 'S.field', 'thm', 0, 'A.lean', 4),
    (6, 'Other', 'ind', 1, 'B.lean', 20),
    (7, 'Other.f', 'thm', 0, 'B.lean', 21),
    (8, 'pc', 'def', 1, 'C.lean', 210),
    (9, 'pc_apply', 'thm', 0, 'C.lean', 210),
    (10, 'sub_eq_zero', 'thm', 0, 'D.lean', 0),
    (11, 'T.helper', 'thm', 1, 'A.lean', 40),
    (12, 'secret@Mod', 'thm', 1, 'A.lean', 30),
    (13, 'shellX', 'thm', 1, 'A.lean', 45),
    (14, 'Def.unused', 'def', 1, 'B.lean', 1),
    (15, 'Child', 'thm', 1, 'E.lean', 1),
    (16, 'Layer', 'thm', 1, 'A.lean', 46),
    (17, 'Aux.thing', 'thm', 1, 'F.lean', 2),
    (18, 'Other.mk', 'ctor', 0, 'B.lean', 20),
    (19, 'sub_eq_zero._simp_9', 'thm', 1, 'C.lean', 9),
]
EDGES = {0: [1, 4, 8, 11, 12, 13, 16], 16: [15], 3: [0], 2: [14], 1: [17], 7: [6], 19: [0]}


class FakeMap:
    def __init__(self):
        self.db = sqlite3.connect(':memory:')
        self.db.execute('CREATE TABLE decl(id INTEGER PRIMARY KEY, name TEXT, short TEXT, kind TEXT, '
                        'project INTEGER, file TEXT, line INTEGER)')
        self.db.execute('CREATE TABLE sources(id INTEGER PRIMARY KEY, signature TEXT, body TEXT, kind TEXT, '
                        'file TEXT, line INTEGER)')
        for id_, name, kind, project, file, line in DECLS:
            self.db.execute('INSERT INTO decl VALUES (?,?,?,?,?,?,?)',
                            (id_, name, name.rsplit('.', 1)[-1], kind, project, file, line))
            self.db.execute('INSERT INTO sources VALUES (?,?,?,?,?,?)',
                            (id_, f'theorem {name} : True', '', kind, file, line))
        self.reverse = {}
        for node, uses in EDGES.items():
            for other in uses:
                self.reverse.setdefault(other, []).append(node)

    def query(self, sql, *params):
        return self.db.execute(sql, params)

    def neighbors(self, node, reverse=False):
        return (self.reverse if reverse else EDGES).get(node, [])

    def resolve(self, name):
        return nav.resolve_declaration(self.db, name)[0]

    def label(self, node):
        return self.query('SELECT name FROM decl WHERE id=?', node).fetchone()[0]


PROJECT = ['Plan.lemma', 'Plan.lemma._proof_1', 'Gap.lemma', 'Def.unused', 'After.T', 'S.field', 'Other.f',
           'Other.mk.injEq', 'pc_apply', 'sub_eq_zero._simp_1', 'T.helper', 'T._simp_1_2',
           '_private.Mod.0.secret', 'shellX', 'Layer', 'Aux.thing']
OWNERS = {
    'Plan.lemma._proof_1': [('Plan.lemma', 'Proj.A')],
    'sub_eq_zero._simp_1': [('sub_eq_zero', 'Mathlib.Algebra.Group.Basic')],
    'sub_eq_zero._simp_9': [('sub_eq_zero', 'Mathlib.Algebra.Group.Basic')],
    'T._simp_1_2': [('T', 'Proj.A')],
    'T.helper': [('T', 'Proj.A')],
    'S.field': [('S', 'Proj.A')],
    'Other.f': [('Other', 'Proj.B')],
    'Other.mk.injEq': [('Other', 'Proj.B'), ('Other.mk', 'Proj.B')],
}
FIELDS = {'S.field': 'S', 'Other.f': 'Other', 'Other.mk': 'Other'}
TYPES = {'Plan.lemma': {'Aux.thing'}, 'Gap.lemma': {'Def.unused'}}


class WhitelistTest(unittest.TestCase):
    def classify(self, project=PROJECT, used=frozenset({'Plan.lemma', 'S', 'pc', 'Child'}), given=()):
        return lean_verify.whitelist(
            FakeMap(), 'T', set(used), list(project), {'Proj'}, given=set(given), owners=OWNERS, fields=FIELDS,
            types=TYPES, shells={'shellX'}, units={'Child'}, hidden=lean_verify.forbidden_names('T', {}))

    def test_three_categories(self):
        result = self.classify()
        # (c) the target, its helpers and anything depending on it.
        self.assertEqual(result['forbidden'], {
            'After.T': 'depends on the target',
            'T.helper': 'the target',
            'T._simp_1_2': 'the target',
            '_private.Mod.0.secret': "the target's private helper",
            'shellX': "the target's shell",
            'Layer': "the target's own layer above its units",
        })
        # (b) Other comes in through a field and a generated constructor lemma; Def.unused is
        # only the definition Gap.lemma is stated with, so it belongs to that gap.
        self.assertEqual(result['plan_gaps'], [
            dict(name='Gap.lemma', statement='theorem Gap.lemma : True'),
            dict(name='Other', statement='theorem Other : True'),
        ])
        # (a) everything else: Plan.lemma and its _proof_1, S.field (S is in the plan), pc_apply
        # (@[simps] of pc), sub_eq_zero._simp_1 (auxiliary of a Mathlib lemma), Aux.thing (in the
        # statement of Plan.lemma).

    def test_field_of_structure_in_allowed_statement(self):
        result = self.classify(project=['Other.f'], given={'Other'})
        self.assertEqual(result, dict(forbidden={}, plan_gaps=[]))

    def test_plan_names_stay_allowed(self):
        # A name the plan lists (and the old rule accepted) is never reclassified.
        result = self.classify(project=['T._simp_1_2'], used={'T._simp_1_2'})
        # Not in the map, so it resolves to its owner, the target.
        self.assertEqual(result['forbidden'], {'T._simp_1_2': 'the target'})
        result = self.classify(project=['Plan.lemma'], used={'Plan.lemma'})
        self.assertEqual(result, dict(forbidden={}, plan_gaps=[]))

    def test_generated_looking_name_depending_on_target(self):
        # A Mathlib owner frees a generated auxiliary, but never one the target is reachable from.
        result = self.classify(project=['sub_eq_zero._simp_9', 'sub_eq_zero._simp_1'])
        self.assertEqual(result, dict(forbidden={'sub_eq_zero._simp_9': 'depends on the target'}, plan_gaps=[]))

    def test_generated_owner(self):
        owners = {'foo.match_1.eq_1': [('foo', 'P'), ('foo.match_1', 'P')], 'S.mk.injEq': [('S', 'P'), ('S.mk', 'P')],
                  'Foo.inj': [('Foo', 'P')], 'Foo.bar': [('Foo', 'P')]}
        self.assertEqual(lean_verify.generated_owner('foo.match_1.eq_1', owners), ('foo', 'P'))
        self.assertEqual(lean_verify.generated_owner('S.mk.injEq', owners), ('S.mk', 'P'))
        self.assertEqual(lean_verify.generated_owner('Foo.inj', owners), ('Foo', 'P'))
        self.assertIsNone(lean_verify.generated_owner('Foo.bar', owners))
        self.assertIsNone(lean_verify.generated_owner('unknown._simp_1', owners))


if __name__ == '__main__':
    unittest.main()
