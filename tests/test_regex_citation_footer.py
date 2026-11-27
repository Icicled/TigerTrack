"""Document-level regex postprocessing of verified citations only."""
import unittest
from src.evidence_citations import resolve_catalog_answer

RESULT = {'status': 'RAG_EVIDENCE_RETRIEVED', 'evidence': [
    {'text': 'Synthetic fixture', 'metadata': {'source_file': name, 'catalog_pages': [page]}}
    for name, page in [('2018-19_undergrad.pdf', 348), ('2018-19_undergrad.pdf', 349),
                       ('2018-19_undergrad.pdf', 351), ('2025-26_undergrad.pdf', 372)]]}

# Reconstruct model markers from the user's displayed example; not a raw Gemini log.
RAW = '''Under the 2018–2019 catalog, the Systems Track for the Information Systems major requires specific coursework as well as elective choices [S1].



Here are the required courses for the Systems Track:

- **COSC 336** – Data Structures and Algorithm Analysis (4 units) [S1]
- **COSC 412** – Software Engineering (3 units) [S1]
- **COSC 436** – Object-Oriented Design & Programming (3 units) [S1]
- **COSC 484** – Web-Based Program (3 units) [S2]
- **CIS 440** – System Development / E-Commerce (3 units) [S2]

In addition to those required courses, you need to select two courses (totaling 6 units) from the following elective list:

- **CIS 212** – Intro to Business Prog or **CIS 265** – Visual Basic Programming
- **CIS 377** – Information Systems Security
- **CIS 397** – Internship in CIS
- **CIS 425** – Decision Support Systems
- **CIS 426** – Gaming Interface Design
- **CIS 433** – Select Topics Info Syst
- **CIS 468** – Applied Data Mining and Visual Analytics
- **CIS 495** – Independent Study in Computer Information Systems
- **ITEC 345** – Scripting Languages
- **ITEC 423** – Emerging Internet Technologies
- **ITEC 427** – Cloud Computing for Enterprises [S2]

Please keep in mind that this covers the Systems Track specifics and does not represent an exhaustive list of all general core or foundational major requirements for the entire degree [S1]. Let me know if you would like to explore any other catalog requirements or track details!'''

class RegexCitationFooterTests(unittest.TestCase):
    def test_reported_full_answer(self):
        answer, v = resolve_catalog_answer(RAW, RESULT)
        self.assertEqual(answer, RAW.replace(' [S1]', '').replace(' [S2]', '') + '\n\n(2018-19_undergrad.pdf, pp. 348–349)')
        self.assertEqual(v.warnings, ())
        self.assertEqual(v.citation_diagnostics['reference_count'], 8)
        self.assertEqual(v.citation_diagnostics['matched_pdf_count'], 8)
        self.assertEqual(v.citation_diagnostics['display_citations_consolidated'], 7)
        self.assertEqual(v.citation_diagnostics['display_citation_formatting'], 'consolidated')

    def test_only_cited_pages_in_footer(self):
        answer, v = resolve_catalog_answer('First [S1]. Second [S3]. Again [S1].', RESULT)
        self.assertEqual(answer, 'First. Second. Again.\n\n(2018-19_undergrad.pdf, pp. 348, 351)')
        self.assertEqual(v.warnings, ())

    def test_single_citation_unchanged(self):
        answer, v = resolve_catalog_answer('First [S1].', RESULT)
        self.assertEqual(answer, 'First (2018-19_undergrad.pdf, p. 348).')
        self.assertEqual(v.citation_diagnostics['display_citations_consolidated'], 0)

    def test_raw_pdf_warning_not_concealed(self):
        raw = 'First (2018-19_undergrad.pdf, p. 348). Again (2018-19_undergrad.pdf, p. 348).'
        answer, v = resolve_catalog_answer(raw, RESULT)
        self.assertEqual(answer, raw)
        self.assertTrue(v.allowed)
        self.assertIn('RAW_PDF_REFERENCE', v.warnings)
        self.assertEqual(v.citation_diagnostics['display_citations_consolidated'], 0)
        self.assertEqual(v.citation_diagnostics['display_citation_formatting'], 'citation_warnings')

    def test_adjacent_markers(self):
        answer, v = resolve_catalog_answer('First [S1][S2]. Again [S1].', RESULT)
        self.assertEqual(answer, 'First. Again.\n\n(2018-19_undergrad.pdf, pp. 348–349)')
        self.assertEqual(v.citation_diagnostics['reference_count'], 3)
        self.assertEqual(v.citation_diagnostics['display_citations_consolidated'], 2)

if __name__ == '__main__': unittest.main()
