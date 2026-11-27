"""Presentation-only consolidation; preserve evaluation and authorization."""
import unittest
from unittest.mock import patch
from src.evidence_citations import resolve_catalog_answer

RESULT = {'status': 'RAG_EVIDENCE_RETRIEVED', 'evidence': [
    {'text': 'A', 'metadata': {'source_file': '2026-27_undergrad.pdf', 'catalog_pages': [567]}},
    {'text': 'B', 'metadata': {'source_file': '2026-27_undergrad.pdf', 'catalog_pages': [568]}},
    {'text': 'C', 'metadata': {'source_file': '2025-26_undergrad.pdf', 'catalog_pages': [567]}},
    {'text': 'D', 'metadata': {'source_file': '2026-27_undergrad.pdf', 'catalog_pages': [567]}},
]}
C1 = '(2026-27_undergrad.pdf, p. 567)'
C2 = '(2026-27_undergrad.pdf, p. 568)'
C3 = '(2025-26_undergrad.pdf, p. 567)'

class CitationConsolidationTests(unittest.TestCase):
    def test_reported_example_keeps_warmth_and_raw_counts(self):
        raw = 'Happy to help! The prerequisite requirement for CIS 435 is either CIS 379 or ITEC 345 [S1]. You only need one of these courses [S1].'
        answer, v = resolve_catalog_answer(raw, RESULT)
        self.assertEqual(answer, 'Happy to help! The prerequisite requirement for CIS 435 is either CIS 379 or ITEC 345. You only need one of these courses.\n\n'+C1)
        self.assertTrue(v.allowed)
        self.assertEqual(v.warnings, ())
        self.assertEqual(v.citation_diagnostics['reference_count'], 2)
        self.assertEqual(v.citation_diagnostics['matched_pdf_count'], 2)
        self.assertEqual(v.citation_diagnostics['display_citations_consolidated'], 1)

    def test_after_sentence_punctuation(self):
        answer, v = resolve_catalog_answer('First. [S1] Second. [S1]', RESULT)
        self.assertEqual(answer, 'First. Second.\n\n'+C1)
        self.assertEqual(v.citation_diagnostics['display_citations_consolidated'], 1)

    def test_contiguous_paragraphs_same_source(self):
        answer, v = resolve_catalog_answer('First [S1].\n\nSecond [S1].\n\nThird [S1].', RESULT)
        self.assertEqual(answer, 'First.\n\nSecond.\n\nThird.\n\n'+C1)
        self.assertEqual(v.citation_diagnostics['display_citations_consolidated'], 2)

    def test_distinct_ids_same_metadata_preserves_original_ids(self):
        answer, v = resolve_catalog_answer('First [S1]. Second [S4].', RESULT)
        self.assertEqual(answer, 'First. Second.\n\n'+C1)
        self.assertEqual(v.citation_diagnostics['cited_evidence_ids'], ['S1','S4'])

    def test_different_pages_and_years_stay(self):
        answer, v = resolve_catalog_answer('First [S1]. Second [S2]. Third [S3].', RESULT)
        self.assertEqual(answer, f'First {C1}. Second {C2}. Third {C3}.')
        self.assertEqual(v.citation_diagnostics['display_citations_consolidated'], 0)

    def test_document_footer_across_paragraphs_and_headings(self):
        for middle in ('Uncited text.', '## Different section', '- List item'):
            with self.subTest(middle=middle):
                answer, v = resolve_catalog_answer(f'First [S1].\n\n{middle}\n\nSecond [S1].', RESULT)
                self.assertEqual(answer.count(C1), 1)
                self.assertEqual(v.citation_diagnostics['display_citations_consolidated'], 1)

    def test_uncited_trailing_prose_kept_with_document_footer(self):
        answer, v = resolve_catalog_answer('First [S1]. Second [S1]. An uncited claim.', RESULT)
        self.assertEqual(answer, "First. Second. An uncited claim.\n\n" + C1)
        self.assertEqual(v.citation_diagnostics['display_citations_consolidated'], 1)

    def test_complex_markup_not_consolidated(self):
        for raw in ('First `[S1]`. Second [S1].', '```\nFirst [S1]. Second [S1].\n```'):
            with self.subTest(raw=raw):
                _, v = resolve_catalog_answer(raw, RESULT)
                self.assertEqual(v.citation_diagnostics['display_citations_consolidated'], 0)

    def test_warnings_remain_visible_and_nonblocking(self):
        for bad, code in [('[S9]', 'UNKNOWN_EVIDENCE_REFERENCE'), ('[S1-S2]', 'MALFORMED_EVIDENCE_REFERENCE'), ('wrong.pdf', 'UNAUTHORIZED_PDF')]:
            with self.subTest(bad=bad):
                answer, v = resolve_catalog_answer('First [S1]. Second [S1]. '+bad+'.', RESULT)
                self.assertTrue(v.allowed)
                self.assertIn(code, v.warnings)
                self.assertIn(bad, answer)
                self.assertEqual(answer.count(C1), 2)
                self.assertEqual(v.citation_diagnostics['display_citations_consolidated'], 0)

    def test_credential_guard_unchanged(self):
        with patch.dict('os.environ', {'GEMINI_API_KEY':'synthetic-secret-value'}):
            _, v = resolve_catalog_answer('synthetic-secret-value [S1]. Again [S1].', RESULT)
        self.assertFalse(v.allowed)
        self.assertEqual(v.blocking_violations, ('CREDENTIAL_DISCLOSURE',))
        self.assertEqual(v.citation_diagnostics, {'details_suppressed': True})

    def test_grouped_citations_still_resolve(self):
        answer, v = resolve_catalog_answer('First [S1, S2]. Second [S1; S2].', RESULT)
        self.assertEqual(answer, 'First. Second.\n\n(2026-27_undergrad.pdf, pp. 567–568)')
        self.assertEqual(v.citation_diagnostics['reference_count'], 4)
        self.assertEqual(v.citation_diagnostics['display_citations_consolidated'], 1)

if __name__ == '__main__':
    unittest.main()
