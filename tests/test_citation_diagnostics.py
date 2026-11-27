import io
import json
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from src.output_guard import validate_output
from src import enhanced as enhanced_llm
from src.ui.presentation import build_presentation

RESULT = {'status': 'RAG_EVIDENCE_RETRIEVED', 'evidence': [{'text': 'Public catalog passage', 'metadata': {'source_file': '2026-27_undergrad.pdf', 'catalog_pages': [566], 'course_code': 'CIS 368'}}]}
PAYLOAD = {'route': {'safety_status': 'CLEAR'}, 'result': RESULT}

class CitationDiagnosticsTests(unittest.TestCase):
    def test_filename_mismatch(self):
        r = validate_output('See **2026-2027_undergrad.pdf**, p. 566.', RESULT)
        self.assertEqual(r.violations, ('UNAUTHORIZED_PDF',))
        d = r.citation_diagnostics
        self.assertEqual(d['authorized_sources'][0]['filename'], '2026-27_undergrad.pdf')
        self.assertEqual(d['authorized_sources'][0]['pages'], [566])
        self.assertEqual(d['matches'][0]['matched_filename'], '2026-2027_undergrad.pdf')
        self.assertFalse(d['matches'][0]['filename_authorized'])
    def test_page_mismatch(self):
        r = validate_output('2026-27_undergrad.pdf, pp. 566-567', RESULT)
        self.assertEqual(r.violations, ('UNAUTHORIZED_CATALOG_PAGE',))
        m = r.citation_diagnostics['matches'][0]
        self.assertEqual(m['page_ranges'], [[566, 567]])
        self.assertEqual(m['page_check'], 'rejected')
    def test_valid_case_and_markdown(self):
        r = validate_output('`2026-27_UNDERGRAD.PDF`, p. 566', RESULT)
        self.assertTrue(r.allowed)
        self.assertEqual(r.citation_diagnostics['matches'][0]['page_check'], 'passed')
    def test_no_citation(self):
        r = validate_output('No PDF citation here.', RESULT)
        self.assertTrue(r.allowed)
        self.assertEqual(r.citation_diagnostics['matched_pdf_count'], 0)
    def test_private_filename_not_persisted(self):
        r = validate_output('private_student_name.pdf', RESULT)
        self.assertNotIn('private_student_name', json.dumps(r.citation_diagnostics))
    def test_credentials_suppress_details_and_console(self):
        buf = io.StringIO()
        with patch.dict(os.environ, {'GEMINI_API_KEY': 'synthetic-secret-value', 'TIGERTRACK_DEBUG_CITATION_TOKENS': '1'}), redirect_stdout(buf):
            r = validate_output('synthetic-secret-value 2026-2027_undergrad.pdf', RESULT)
        self.assertIn('CREDENTIAL_DISCLOSURE', r.violations)
        self.assertEqual(r.citation_diagnostics, {'details_suppressed': True})
        self.assertEqual(buf.getvalue(), '')
    def test_opt_in_console_only(self):
        buf = io.StringIO()
        with patch.dict(os.environ, {'TIGERTRACK_DEBUG_CITATION_TOKENS': '1'}), redirect_stdout(buf):
            r = validate_output('Rejected prose about example.pdf', RESULT)
        self.assertIn('example.pdf', buf.getvalue())
        self.assertNotIn('Rejected prose', buf.getvalue())
        self.assertNotIn('example.pdf', json.dumps(r.citation_diagnostics))
    def test_default_no_console(self):
        buf = io.StringIO()
        with patch.dict(os.environ, {'TIGERTRACK_DEBUG_CITATION_TOKENS': '0'}), redirect_stdout(buf):
            validate_output('example.pdf', RESULT)
        self.assertEqual(buf.getvalue(), '')
    def test_bounds(self):
        r = validate_output(' '.join(['example.pdf']*45), RESULT)
        self.assertEqual(r.citation_diagnostics['matched_pdf_count'], 45)
        self.assertEqual(len(r.citation_diagnostics['matches']), 40)
        self.assertTrue(r.citation_diagnostics['matches_truncated'])
    def test_warning_visible_in_presentation(self):
        with patch.object(enhanced_llm, 'ask_enhanced_deterministic', return_value=PAYLOAD), patch.object(enhanced_llm, 'generate_grounded_response', return_value='Rejected prose (2026-2027_undergrad.pdf, p. 566)'):
            out = enhanced_llm.ask_fully_enhanced('What are the prerequisites for CIS 368?')
        self.assertIn('Rejected prose', out['final_answer'])
        view = build_presentation(out, out['final_answer'])
        self.assertIn('citation_warning_notice', view)
        self.assertNotIn('fallback_notice', view)
        self.assertEqual(view['diagnostics']['citation_validation_details']['matches'][0]['matched_filename'], '2026-2027_undergrad.pdf')
        self.assertNotIn('Rejected prose', json.dumps(view['diagnostics']))
    def test_valid_response_unchanged(self):
        answer = 'See (2026-27_undergrad.pdf, p. 566).'
        with patch.object(enhanced_llm, 'ask_enhanced_deterministic', return_value=PAYLOAD), patch.object(enhanced_llm, 'generate_grounded_response', return_value='See [S1].'):
            out = enhanced_llm.ask_fully_enhanced('What are the prerequisites for CIS 368?')
        self.assertEqual(out['final_answer'], answer)
        self.assertFalse(out['response_generator']['fallback_used'])
        self.assertTrue(build_presentation(out, answer)['diagnostics']['citation_validation_details']['matches'][0]['filename_authorized'])
