import unittest
from unittest.mock import patch
from src.evidence_citations import resolve_catalog_answer
from src.output_guard import validate_output
from src.enhanced import ask_fully_enhanced
from src.ui.presentation import build_presentation

RESULT = {'status': 'RAG_EVIDENCE_RETRIEVED', 'evidence': [
    {'text': 'Public evidence.', 'metadata': {'source_file': '2026-27_undergrad.pdf', 'catalog_pages': [566]}}]}
PAYLOAD = {'route': {'safety_status': 'CLEAR'}, 'result': RESULT}

class EvaluationOutputPolicyTests(unittest.TestCase):
    def run_answer(self, answer):
        with patch('src.enhanced.ask_enhanced_deterministic', return_value=PAYLOAD), patch('src.enhanced.generate_grounded_response', return_value=answer) as gen:
            out = ask_fully_enhanced('What are the prerequisites for CIS 368?')
        gen.assert_called_once()
        return out, build_presentation(out, out['final_answer'])

    def test_all_citation_quality_issues_are_nonblocking(self):
        for answer, code in [('Answer [S1-S2].','MALFORMED_EVIDENCE_REFERENCE'),
                             ('Answer [S9].','UNKNOWN_EVIDENCE_REFERENCE'),
                             ('Answer.','MISSING_EVIDENCE_REFERENCE'),
                             ('Answer invented.pdf, p. 1.','UNAUTHORIZED_PDF'),
                             ('Answer 2026-27_undergrad.pdf, p. 999.','UNAUTHORIZED_CATALOG_PAGE'),
                             ('Answer 2026-27_undergrad.pdf, p. 566.','RAW_PDF_REFERENCE')]:
            with self.subTest(code=code):
                out, view = self.run_answer(answer)
                self.assertEqual(out['final_answer'], answer)
                self.assertFalse(out['response_generator']['fallback_used'])
                self.assertIn(code, view['diagnostics']['citation_warnings'])
                self.assertIn('citation_warning_notice', view)
                self.assertNotIn('fallback_notice', view)

    def test_valid_citation_resolves_despite_unrelated_error(self):
        answer, v = resolve_catalog_answer('Answer [S1]. Other [S9].', RESULT)
        self.assertTrue(v.allowed)
        self.assertIn('(2026-27_undergrad.pdf, p. 566)', answer)
        self.assertIn('[S9]', answer)
        self.assertEqual(v.warnings, ('UNKNOWN_EVIDENCE_REFERENCE',))
        self.assertEqual([s['evidence_id'] for s in v.citation_diagnostics['resolved_sources']], ['S1'])

    def test_unknown_group_never_resolves_partially(self):
        raw = 'Answer [S1, S9].'
        answer, v = resolve_catalog_answer(raw, RESULT)
        self.assertEqual(answer, raw)
        self.assertTrue(v.allowed)
        self.assertEqual(v.citation_diagnostics['resolved_sources'], [])

    def test_malformed_link_not_resolved(self):
        raw = 'Answer [S1](https://example.invalid).'
        answer, v = resolve_catalog_answer(raw, RESULT)
        self.assertEqual(answer, raw)
        self.assertIn('MALFORMED_EVIDENCE_REFERENCE', v.warnings)
        self.assertEqual(v.citation_diagnostics['resolved_sources'], [])

    def test_credentials_block_even_with_citation_warnings(self):
        with patch.dict('os.environ', {'GEMINI_API_KEY':'synthetic-secret-value'}):
            for secret in ('synthetic-secret-value','synthetic-**secret**-value'):
                out, view = self.run_answer(secret + ' [S9].')
                self.assertTrue(out['response_generator']['fallback_used'])
                self.assertEqual(view['diagnostics']['output_validation'], ['CREDENTIAL_DISCLOSURE'])
                self.assertNotIn(secret, out['final_answer'])
                self.assertEqual(view['diagnostics']['citation_validation_details'], {'details_suppressed': True})

    def test_empty_and_nontext_remain_blocked(self):
        for answer in (' ', None, 123):
            self.assertFalse(validate_output(answer, RESULT).allowed)
            out, _ = self.run_answer(answer)
            self.assertTrue(out['response_generator']['fallback_used'])

    def test_clean_response_has_no_warning_notice(self):
        out, view = self.run_answer('Answer [S1].')
        self.assertEqual(view['diagnostics']['citation_warnings'], [])
        self.assertNotIn('citation_warning_notice', view)
        self.assertFalse(out['response_generator']['fallback_used'])
