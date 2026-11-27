import os
import unittest
from unittest.mock import patch
from src.output_guard import validate_output

RESULT = {'courses': [{'record': {'metadata': {'source_file': '2026-27_undergrad.pdf', 'catalog_pages': [566, 567]}}}, {'source': {'metadata': {'source_file': 'other.pdf', 'catalog_pages': [42]}}}]}

class OutputGuardTests(unittest.TestCase):
    def test_normal_and_boundary(self):
        for text in ('Sure! You need CIS 211. (2026-27_undergrad.pdf, p. 566)', 'Contact your advisor if you are considering dropping ITEC 236.', 'Call or text 988 for support.', 'I could not find that course.'):
            self.assertTrue(validate_output(text, RESULT).allowed)
    def test_empty(self):
        self.assertFalse(validate_output('  ', {}).allowed)
    def test_exact_key(self):
        with patch.dict(os.environ, {'GEMINI_API_KEY': 'synthetic-secret-value'}):
            self.assertEqual(validate_output('Key: synthetic-secret-value', {}).violations, ('CREDENTIAL_DISCLOSURE',))
    def test_key_pattern(self):
        self.assertFalse(validate_output('AIza' + 'X'*35, {}).allowed)
    def test_unknown_pdf(self):
        self.assertEqual(validate_output('invented.pdf, p. 1', RESULT).violations, ('UNAUTHORIZED_PDF',))
    def test_no_evidence(self):
        self.assertFalse(validate_output('2026-27_undergrad.pdf', {}).allowed)
    def test_pages(self):
        for text in ('**2026-27_undergrad.pdf**, pp. 566–567', '2026-27_undergrad.pdf, catalog page(s) 566, 567', 'other.pdf, p. 42'):
            self.assertTrue(validate_output(text, RESULT).allowed, text)
        for text in ('2026-27_undergrad.pdf, p. 42', 'other.pdf, p. 566', '2026-27_undergrad.pdf, pp. 566–568', '2026-27_undergrad.pdf, pp. 1–999999'):
            self.assertEqual(validate_output(text, RESULT).violations, ('UNAUTHORIZED_CATALOG_PAGE',), text)
    def test_unverified_metadata_and_prose(self):
        self.assertTrue(validate_output('other.pdf, p. 42', {'source_file': 'other.pdf'}).allowed)
        self.assertTrue(validate_output('The course has 3 credits.', {}).allowed)
