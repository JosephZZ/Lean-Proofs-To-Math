"""Incremental `patch` of the Lean prover (lean_patch) and the configurable effort."""
import os
import subprocess
import sys
import unittest

import lean_patch

BASE = '''import Mathlib

namespace Foo

variable {n : ℕ}

/-- helper -/
lemma helper (h : 0 < n) : 0 < n + 1 := by
  sorry

@[simp] theorem other : 1 = 1 := rfl

theorem T_rec : 0 < n + 1 := by
  exact helper sorry

end Foo
'''


class Patch(unittest.TestCase):
    def test_replace_keeps_rest(self):
        code, summary = lean_patch.apply(BASE, '/-- helper -/\nlemma helper (h : 0 < n) : 0 < n + 1 := by\n  omega\n', 'Foo.T_rec')
        self.assertIn('  omega\n', code)
        self.assertNotIn('lemma helper (h : 0 < n) : 0 < n + 1 := by\n  sorry', code)
        self.assertEqual(code.count('lemma helper'), 1)
        self.assertTrue(code.startswith('import Mathlib\n\nnamespace Foo\n\nvariable {n : ℕ}\n'))
        self.assertTrue(code.endswith('end Foo\n'))
        self.assertEqual(summary['replaced'], ['helper'])
        self.assertEqual(summary['added'], [])

    def test_new_declaration_goes_before_target(self):
        code, summary = lean_patch.apply(BASE, 'lemma aux : 2 = 2 := rfl\n', 'Foo.T_rec')
        self.assertLess(code.index('lemma aux'), code.index('theorem T_rec'))
        self.assertGreater(code.index('lemma aux'), code.index('theorem other'))
        self.assertEqual(summary['added'], ['aux'])

    def test_new_declaration_before_next_replaced_one(self):
        code, _ = lean_patch.apply(BASE, 'lemma aux : 2 = 2 := rfl\n\n@[simp] theorem other : 1 = 1 := by rfl\n')
        self.assertLess(code.index('lemma aux'), code.index('theorem other'))
        self.assertIn('theorem other : 1 = 1 := by rfl', code)

    def test_attribute_and_doc_comment_replaced_with_declaration(self):
        code, _ = lean_patch.apply(BASE, 'theorem other : 1 = 1 := by rfl\n', 'Foo.T_rec')
        self.assertNotIn('@[simp]', code)

    def test_rejections(self):
        for patch in ('example : True := trivial\n', 'open Nat\n', 'lemma a : True := trivial\nlemma a : True := trivial\n'):
            with self.assertRaises(ValueError):
                lean_patch.apply(BASE, patch, 'Foo.T_rec')
        with self.assertRaises(ValueError):
            lean_patch.apply('', 'lemma a : True := trivial\n')


class Effort(unittest.TestCase):
    def test_env_override(self):
        code = 'import model_client; print(model_client.EFFORTS["lean_prover"], model_client.EFFORTS["editor"])'
        env = dict(os.environ)
        env.pop('RH_V2_EFFORT_LEAN_PROVER', None)
        default = subprocess.run([sys.executable, '-B', '-c', code], env=env, capture_output=True, text=True, check=True)
        self.assertEqual(default.stdout.split(), ['medium', 'high'])
        env['RH_V2_EFFORT_LEAN_PROVER'] = 'high'
        changed = subprocess.run([sys.executable, '-B', '-c', code], env=env, capture_output=True, text=True, check=True)
        self.assertEqual(changed.stdout.split(), ['high', 'high'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
