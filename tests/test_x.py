"""lean_prover schema rejection (U0.5.3.1.1): a deliverable with `report.compiled` was reported as
"'nav' is a required property". The error must name the deliverable's fields; `compiled` is accepted."""
import unittest

from jsonschema import ValidationError

import model_client
import pipeline

REPORT = dict(compilation='compiled with one sorry', sorry_goals=['⊢ False'], deviations=[], proposals=[],
              lean_notes=[], library_issues=[])


def deliverable(**report):
    return {'reconstructed': 'theorem T_rec : True := trivial', 'report': report}


class LeanProverSchema(unittest.TestCase):
    def test_accepts_full_deliverable_and_nav(self):
        pipeline.validate_answer('lean_prover', deliverable(**REPORT))
        pipeline.validate_answer('lean_prover', {'nav': [['check', 'file']]})

    def test_compiled_is_accepted_as_compilation(self):
        report = {key: value for key, value in REPORT.items() if key != 'compilation'}
        answer = pipeline.validate_answer('lean_prover', deliverable(compiled='last check ok', **report))
        self.assertEqual(answer['report']['compilation'], 'last check ok')
        self.assertNotIn('compiled', answer['report'])

    def test_compiled_flag_becomes_text(self):
        report = {key: value for key, value in REPORT.items() if key != 'compilation'}
        answer = pipeline.validate_answer('lean_prover', deliverable(compiled=True, **report))
        self.assertEqual(answer['report']['compilation'], 'true')

    def test_missing_field_is_named_not_nav(self):
        report = {key: value for key, value in REPORT.items() if key != 'lean_notes'}
        with self.assertRaises(ValidationError) as caught:
            pipeline.validate_answer('lean_prover', deliverable(**report))
        message = caught.exception.message
        self.assertIn('lean_notes', message)
        self.assertIn('report', message)
        self.assertNotIn("'nav'", message)

    def test_unexpected_field_and_missing_report(self):
        with self.assertRaises(ValidationError) as caught:
            pipeline.validate_answer('lean_prover', {'reconstructed': 'x', 'status': 'done'})
        message = caught.exception.message
        self.assertIn("'report' is a required property", message)
        self.assertIn("'status' was unexpected", message)

    def test_unrecognizable_reply_names_both_shapes(self):
        with self.assertRaises(ValidationError) as caught:
            pipeline.validate_answer('lean_prover', {'answer': 'done'})
        message = caught.exception.message
        self.assertIn('nav', message)
        self.assertIn('reconstructed, report', message)
        with self.assertRaises(ValidationError):
            pipeline.validate_answer('lean_prover', 'plain text')

    def test_bad_nav_still_reported_as_nav(self):
        with self.assertRaises(ValidationError) as caught:
            pipeline.validate_answer('lean_prover', {'nav': [['check']]})
        self.assertIn('nav', caught.exception.message)

    def test_every_oneof_role_describes_without_ref_errors(self):
        for role in ('verifier', 'editor', 'plan_review', 'claim', 'back_translation', 'lean_prover'):
            if model_client.schema(role).get('oneOf'):
                self.assertIn('top-level fields', model_client.describe_violation(role, {'zzz': 1}))
                keys = {key: 1 for branch in model_client.schema(role)['oneOf'] for key in branch.get('properties', ())}
                self.assertTrue(model_client.describe_violation(role, keys))

    def test_prompt_names_the_report_fields(self):
        text = (model_client.PROMPTS / 'lean_prover.md').read_text()
        for field in model_client.schema('lean_prover')['oneOf'][0]['properties']['report']['required']:
            self.assertIn(f'`{field}`', text)


if __name__ == '__main__':
    unittest.main()
