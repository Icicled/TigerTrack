"""Offline course-aware ingestion tests. No API calls."""
import csv
import tempfile
import unittest
from pathlib import Path

from src.rag.ingest import extract_catalogs, remove_running_margins, course_documents, course_preview, source_inventory_audit
from test_rag_boundaries import make_pdf


class TestCourseRecords(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def extract(self, pages, **kwargs):
        make_pdf(self.root / 'catalog.pdf', pages)
        path = self.root / 'manifest.csv'
        with path.open('w', newline='', encoding='utf-8') as file:
            writer = csv.writer(file)
            writer.writerow(['catalog_year', 'source_file', 'start_page', 'end_page',
                             'pdf_page_offset', 'document_type', 'program', 'section'])
            writer.writerow(['2026-2027', 'catalog.pdf', 1, len(pages), 0,
                             'course_descriptions', '', 'Course Descriptions'])
        return extract_catalogs(path, self.root, 'printed', **kwargs)

    def test_full_year_running_headers(self):
        for header in ['Towson University Undergraduate Catalog 2022-2023 355',
                       'Undergraduate Catalog 2022-2023 355',
                       'Undergraduate 26-27 355']:
            with self.subTest(header=header):
                self.assertEqual(remove_running_margins(header + '\nMajor in Information Systems\nBody', 355),
                                 ('Major in Information Systems\nBody', 1))
                self.assertEqual(remove_running_margins('Body\n' + header, 355), ('Body', 1))
                self.assertEqual(remove_running_margins(header, 354), (header, 0))

    def test_course_records_and_cross_page_prerequisite(self):
        result = self.extract([
            ['1 Course Descriptions', 'Course Descriptions', 'Introductory text.'],
            ['2 Computer Information Systems (CIS)', 'Computer Information Systems (CIS)',
             'CIS 334 DATA ORGANIZATION (3)', 'Description continues.'],
            ['Towson University Undergraduate Catalog 2026-2027 3',
             'Prerequisite: COSC 237.', 'CIS 435 HUMAN-COMPUTER', 'INTERACTION (3)',
             'Description for the second course.'],
            ['4 Computer Science (COSC)', 'Computer Science (COSC)',
             'COSC 237 INTRODUCTION TO COMPUTER SCIENCE II (4)', 'Description for the third course.']])
        records = result['chunks']
        self.assertEqual([r['metadata']['course_code'] for r in records], ['CIS 334', 'CIS 435', 'COSC 237'])
        first, second, third = records
        self.assertIn('Prerequisite: COSC 237.', first['text'])
        self.assertNotIn('CIS 435', first['text'])
        self.assertNotIn('Introductory text', first['text'])
        self.assertNotIn('Undergraduate Catalog', first['text'])
        self.assertEqual(first['metadata']['catalog_pages'], [2, 3])
        self.assertEqual(first['metadata']['pdf_pages'], [2, 3])
        self.assertEqual(first['metadata']['catalog_end_page'], 3)
        self.assertEqual(second['metadata']['course_title'], 'HUMAN-COMPUTER INTERACTION')
        self.assertNotIn('Computer Science (COSC)', second['text'])
        self.assertEqual(third['metadata']['units'], '4')
        self.assertEqual(result['course_warnings'], [])

    def test_units_attached_to_description(self):
        result = self.extract([[
            "WMST 485 SEMINAR IN WOMEN'S", "STUDIES (3)Advanced study in women's studies.",
            'Prerequisite: WMST 231.', 'WMST 491 DIRECTED READING (1-4)Independent reading.',
            'Prerequisite: consent of department.' ]])
        first, second = result['chunks']
        self.assertEqual(first['metadata']['course_code'], 'WMST 485')
        self.assertEqual(second['metadata']['course_code'], 'WMST 491')
        self.assertIn('Advanced study', first['text'])
        self.assertNotIn('WMST 491', first['text'])
        self.assertIn('Independent reading.', second['text'])
        self.assertEqual(result['course_warnings'], [])

    def test_standalone_units_attached_to_description(self):
        result = self.extract([[
            'ACCT 301 INTERMEDIATE ACCOUNTING I (3)', 'First description.',
            'ACCT 302 INTERMEDIATE ACCOUNTING II', '(3)Second description.',
            'ACCT 303 INTERMEDIATE ACCOUNTING III', '(3)Third description.']])
        first, second, third = result['chunks']
        self.assertEqual([r['metadata']['course_code'] for r in result['chunks']],
                         ['ACCT 301', 'ACCT 302', 'ACCT 303'])
        self.assertNotIn('Second description', first['text'])
        self.assertIn('Second description.', second['text'])
        self.assertNotIn('Third description', second['text'])
        self.assertEqual(third['metadata']['units'], '3')
        self.assertEqual(result['course_warnings'], [])

    def test_actual_cis_495_to_cosc_109_transition(self):
        result = self.extract([
            ['CIS 495 INDEPENDENT STUDY IN', 'COMPUTER INFORMATION SYSTEMS (3)',
             'Prerequisites: senior standing in CIS and consent of department.'],
            ['Computer Science (COSC)', 'Courses',
             'COSC 109 COMPUTERS AND CREATIVITY',
             '(3)Creative activities involving symbolic manipulation and computer',
             'graphics; animation, dynamic story telling, computer music.',
             'Core: Creativity & Creative Development.',
             'COSC 141 AI TECHNOLOGY IN PRACTICE', '(3)Another description.']])
        first, second, third = result['chunks']
        self.assertEqual([r['metadata']['course_code'] for r in result['chunks']],
                         ['CIS 495', 'COSC 109', 'COSC 141'])
        self.assertTrue(first['text'].endswith('consent of department.'))
        self.assertNotIn('Computer Science (COSC)', first['text'])
        self.assertEqual(first['metadata']['catalog_pages'], [1])
        self.assertEqual(second['metadata']['catalog_pages'], [2])
        self.assertIn('Creative activities', second['text'])
        self.assertNotIn('COSC 141', second['text'])
        self.assertEqual(third['metadata']['units'], '3')
        self.assertEqual(result['course_warnings'], [])

    def test_numeric_only_title_continuations(self):
        result = self.extract([[
            'ENGL 221 BRITISH LITERATURE TO 1798 (3)', 'First description.',
            'ENGL 222 BRITISH LITERATURE SINCE', '1798 (3)Second description.',
            'HIST 331 AMERICAN MILITARY HISTORY:', '1865 - 1950 (3)Third description.',
            'HIST 345 THE AMERICAN COLONIES', '1492-1763 (3)Fourth description.',
            'HIST 360 RECENT AMERICAN HISTORY:', '1945-1975 (3)Fifth description.',
            'HIST 361 ANOTHER COURSE (3)', 'Last description.']])
        records = result['chunks']
        self.assertEqual([r['metadata']['course_code'] for r in records],
                         ['ENGL 221', 'ENGL 222', 'HIST 331', 'HIST 345', 'HIST 360', 'HIST 361'])
        for r, suffix, description in zip(records[1:5],
                ['1798', '1865 - 1950', '1492-1763', '1945-1975'],
                ['Second', 'Third', 'Fourth', 'Fifth']):
            self.assertTrue(r['metadata']['course_title'].endswith(suffix))
            self.assertEqual(r['metadata']['units'], '3')
            self.assertTrue(r['text'].endswith(description + ' description.'))
        self.assertEqual(result['course_warnings'], [])

    def test_fractional_units(self):
        result = self.extract([[
            'MUSA 176 ENSEMBLE: CONDUCTING LAB', 'BAND (0.5)First description.',
            'MUED 301 MARCHING BAND', 'TECHNIQUES (0.5)Second description.',
            'TEST 101 VARIABLE CREDIT (0.5-1.5)Third description.']])
        records = result['chunks']
        self.assertEqual([r['metadata']['units'] for r in records], ['0.5', '0.5', '0.5-1.5'])
        self.assertEqual([r['metadata']['course_code'] for r in records],
                         ['MUSA 176', 'MUED 301', 'TEST 101'])
        self.assertTrue(records[0]['text'].endswith('First description.'))
        self.assertTrue(records[1]['text'].endswith('Second description.'))
        self.assertEqual(result['course_warnings'], [])

    def test_code_only_references_do_not_warn(self):
        refs = ['CHEM 333 & CHEM 333L].', 'COMM 201 [COMM 101].', 'COMM 300 [COMM 480].']
        result = self.extract([['TEST 100 EXAMPLE (3)', 'Prerequisites:', *refs,
                                'TEST 200 UNSUPPORTED TITLE', 'Description without credits.',
                                'TEST 300 NEXT COURSE (3)', 'Final description.']])
        self.assertEqual(len(result['chunks']), 2)
        for ref in refs:
            self.assertIn(ref, result['chunks'][0]['text'])
        self.assertEqual([w['text'] for w in result['course_warnings']], ['TEST 200 UNSUPPORTED TITLE'])

    def test_actual_afst_411_to_ahlt_200_transition(self):
        # Direct extracted text preserves the nonbreaking spaces in the real PDF.
        pages = [
            ("AFST\u00a0411 TOPICS IN AFRICAN AND\nAFRICAN AMERICAN STUDIES (3)"
             "\nPrerequisite: AFST 201 or sophomore standing.",
             {'pdf_page': 528, 'catalog_page': 528}, 0),
            ("Allied Health (AHLT)\nCourses\nAHLT\u00a0200 CCBC-Essex Curriculum (2-36)"
             "Theory and practice of respiratory therapy. 200-level courses from a two-\nyear college."
             "\nAHLT\u00a0300 NEXT COURSE (3)\nNext description.",
             {'pdf_page': 529, 'catalog_page': 529}, 0)]
        records, warnings, _ = course_documents(pages)
        self.assertEqual([d.metadata['course_code'] for d in records],
                         ['AFST 411', 'AHLT 200', 'AHLT 300'])
        self.assertTrue(records[0].page_content.endswith('sophomore standing.'))
        self.assertEqual(records[0].metadata['pdf_pages'], [528])
        self.assertEqual(records[1].metadata['course_title'], 'CCBC-Essex Curriculum')
        self.assertEqual(records[1].metadata['units'], '2-36')
        self.assertIn('Theory and practice', records[1].page_content)
        self.assertNotIn('AHLT 300', records[1].page_content)
        self.assertEqual(warnings, [])

    def test_wrapped_title_case(self):
        records, warnings, _ = course_documents([
            ('TEST\u00a0101 Introduction to\nApplied Computing (3)Description here.',
             {'pdf_page': 1, 'catalog_page': 1}, 0)])
        self.assertEqual(records[0].metadata['course_title'], 'Introduction to Applied Computing')
        self.assertEqual(warnings, [])

    def test_mixed_case_warning_and_prose_reference(self):
        records, warnings, _ = course_documents([
            ('TEST 100 EXAMPLE (3)\nPrerequisite:\nCOSC 237 or consent of instructor (3).'
             '\nTEST\u00a0200 Unrecognized title\nDescription with no credits.'
             '\nTEST 300 NEXT COURSE (3)\nFinal description.',
             {'pdf_page': 1, 'catalog_page': 1}, 0)])
        self.assertEqual([d.metadata['course_code'] for d in records], ['TEST 100', 'TEST 300'])
        self.assertIn('COSC 237 or consent', records[0].page_content)
        self.assertEqual([w['text'] for w in warnings], ['TEST\u00a0200 Unrecognized title'])

    def test_preview_shows_every_cross_page_record(self):
        pages = [(text, {'pdf_page': i, 'catalog_page': i}, 0) for i, text in enumerate([
            'TEST 100 FIRST (3)\nFirst description.',
            'TEST 200 SECOND (3)\nSecond description.',
            'Second continuation.\nTEST 300 THIRD (3)\nThird description.',
            'Third continuation.\nTEST 400 FOURTH (3)\nFinal description.'], 1)]
        records, warnings, _ = course_documents(pages)
        self.assertEqual(warnings, [])
        preview = course_preview(records, [])
        self.assertEqual(preview['cross_page_records'], 2)
        self.assertEqual(len(preview['records']), 4)

    def test_lowercase_prefix_is_preserved(self):
        pages = [('ITEC\u00a0231 FUNDAMENTALS OF WEB TECHNOLOGIES (3)\nFirst description.'
                  '\nITEC\u00a0236 xx FUNDAMENTALS OF\nPROGRAMMING (4)Introduces programming.'
                  '\nPrerequisites: COSC 175 and MATH 115 or higher.'
                  '\nITEC\u00a0250 FUNDAMENTALS OF COMPUTER NETWORKS (3)Next description.',
                  {'pdf_page': 634, 'catalog_page': 634}, 0)]
        records, warnings, _ = course_documents(pages)
        self.assertEqual([d.metadata['course_code'] for d in records], ['ITEC 231', 'ITEC 236', 'ITEC 250'])
        self.assertEqual(records[1].metadata['course_title'], 'xx FUNDAMENTALS OF PROGRAMMING')
        self.assertTrue(records[0].page_content.endswith('First description.'))
        self.assertIn('Prerequisites: COSC 175', records[1].page_content)
        self.assertEqual(warnings, [])

    def test_wrapped_multiple_subject_codes(self):
        pages = [('ISTC 470 SPECIAL TOPICS (1)\nPrerequisite: consent of department.',
                  {'pdf_page': 636, 'catalog_page': 636}, 0),
                 ('Interdisciplinary (IDFA / IDHP / IDIS /\nIDNM)\nCourses\n'
                  'IDFA 104 INTERDISCIPLINARY INTERGROUP DIALOGUE (3)Next description.',
                  {'pdf_page': 637, 'catalog_page': 637}, 0)]
        records, warnings, _ = course_documents(pages)
        self.assertEqual(len(records), 2)
        self.assertTrue(records[0].page_content.endswith('consent of department.'))
        self.assertEqual(records[0].metadata['pdf_pages'], [636])
        self.assertEqual(records[1].metadata['pdf_pages'], [637])
        self.assertEqual(warnings, [])

    def test_alphanumeric_code_with_no_description(self):
        pages = [('HONR 499 HONORS THESIS (3-6)\nFirst description.\nInformation Technology (ITEC)\nCourses\n'
                  'ITEC\u00a0T45 SCRIPTING LANGUAGES (3)\nITEC 201 METROPOLITAN INFORMATION TECHNOLOGY INFRASTRUCTURE (3)Next description.',
                  {'pdf_page': 634, 'catalog_page': 634}, 0)]
        records, warnings, _ = course_documents(pages)
        self.assertEqual([d.metadata['course_code'] for d in records], ['HONR 499', 'ITEC T45', 'ITEC 201'])
        self.assertTrue(records[0].page_content.endswith('First description.'))
        self.assertEqual(records[1].page_content, 'ITEC\u00a0T45 SCRIPTING LANGUAGES (3)')
        self.assertIs(records[1].metadata['description_present'], False)
        self.assertEqual([w['code'] for w in warnings], ['EMPTY_COURSE_BODY'])

    def test_source_inventory_finds_unmatched_candidates(self):
        pages = [('TEST\u00a0100 FIRST (3)\nDescription.\nTEST\u00a0TLL OTHER FORMAT\n'
                  'TEST\u00a0200 SECOND (3)\nDescription.', {'pdf_page': 1, 'catalog_page': 1}, 0)]
        records, _, _ = course_documents(pages)
        audit = source_inventory_audit(pages, records)
        self.assertEqual(audit['source_style_candidate_count'], 3)
        self.assertEqual(audit['unmatched_source_style_candidate_count'], 1)
        self.assertEqual(audit['unmatched_source_style_candidates'][0]['course_code'], 'TEST TLL')

    def test_elective_designations_preserve_boundaries_and_metadata(self):
        pages = [
            ('AMST 497 INTERNSHIP (3-9)First description.\nAnthropology (ANTH)\nCourses\n'
             'ANTH\u00a0LLE ANTH LOWER-LEVEL ELECTIVE\n(1-4)\n'
             'ANTH\u00a0207 CULTURAL ANTHROPOLOGY (3)Next description.',
             {'pdf_page': 530, 'catalog_page': 530}, 0),
            ('LIBR 474 HISTORY (3)Library description.\nLinguistics (LING)\nCourses\n'
             'LING\u00a0ULE LING UPPER-LEVEL ELECTIVE\n(1-6)\n'
             'LING\u00a0111 INTRODUCTION TO HUMAN LANGUAGE (3)Language description.',
             {'pdf_page': 650, 'catalog_page': 650}, 0)]
        records, warnings, _ = course_documents(pages)
        self.assertEqual([d.metadata['course_code'] for d in records],
                         ['AMST 497', 'ANTH LLE', 'ANTH 207', 'LIBR 474', 'LING ULE', 'LING 111'])
        for i, level, units in [(1, 'lower', '1-4'), (4, 'upper', '1-6')]:
            record = records[i]
            self.assertEqual(record.metadata['record_kind'], 'elective_designation')
            self.assertEqual(record.metadata['elective_level'], level)
            self.assertEqual(record.metadata['units'], units)
            self.assertIs(record.metadata['description_present'], False)
            self.assertNotIn('description.', record.page_content)
            self.assertNotIn('Courses', records[i-1].page_content)
            self.assertNotIn('ELECTIVE', records[i-1].page_content)
        self.assertEqual([w['code'] for w in warnings], ['EMPTY_COURSE_BODY'] * 2)
        self.assertEqual(source_inventory_audit(pages, records)['unmatched_source_style_candidate_count'], 0)
        self.assertEqual(course_preview(records, ['ANTH LLE', 'LING ULE'])['elective_designation_count'], 2)

    def test_elective_designation_is_not_department_specific(self):
        records, warnings, _ = course_documents([
            ('TEST 101 FIRST (3)Description.\nTEST\u00a0ULE UPPER-LEVEL ELECTIVE (1-6)\n'
             'TEST 200 SECOND (3)Description.', {'pdf_page': 1, 'catalog_page': 1}, 0)])
        self.assertEqual(records[1].metadata['record_kind'], 'elective_designation')
        self.assertNotIn('record_kind', records[0].metadata)
        self.assertEqual([w['code'] for w in warnings], ['EMPTY_COURSE_BODY'])

    def test_heading_crosses_page(self):
        result = self.extract([['CIS 495 INDEPENDENT STUDY IN'],
                               ['2 Computer Information Systems (CIS)', 'COMPUTER INFORMATION SYSTEMS (1-4)',
                                'Consent is required.']])
        record, = result['chunks']
        self.assertEqual(record['metadata']['course_title'], 'INDEPENDENT STUDY IN COMPUTER INFORMATION SYSTEMS')
        self.assertEqual(record['metadata']['units'], '1-4')
        self.assertEqual(record['metadata']['pdf_pages'], [1, 2])

    def test_preview_scans_interior_pages(self):
        result = self.extract([['1 Course Descriptions', 'Course Descriptions'],
                               ['CIS 334 DATA ORGANIZATION (3)', 'Prerequisite: COSC 237.'],
                               ['CIS 495 INDEPENDENT STUDY (3)', 'Consent required.']],
                              preview=True, course_codes=['CIS 334', 'CIS 999'])
        report, = result['previews']
        self.assertEqual(report['record_count'], 2)
        self.assertEqual(report['requested_codes_not_found'], ['CIS 999'])
        self.assertEqual(report['records'][0]['metadata']['catalog_page'], 2)
        self.assertEqual(result['chunks'], [])

    def test_no_course_headers_is_error(self):
        with self.assertRaisesRegex(ValueError, 'No course headings found'):
            self.extract([['No valid course heading.']])

    def test_duplicate_course_codes_are_reported(self):
        result = self.extract([['CIS 433 SPECIAL TOPICS (3)', 'First description.',
                               'CIS 433 SPECIAL TOPICS (3)', 'Second description.']])
        self.assertEqual(len(result['chunks']), 2)
        self.assertIn('DUPLICATE_COURSE_CODE', [w['code'] for w in result['course_warnings']])

    def test_course_reference_not_a_heading(self):
        result = self.extract([['CIS 334 DATA ORGANIZATION (3)', 'Prerequisites:',
                               'COSC 237 or consent of instructor.', 'CIS 435 HUMAN COMPUTER INTERACTION (3)',
                               'Description.']])
        self.assertEqual(len(result['chunks']), 2)
        self.assertIn('COSC 237 or consent', result['chunks'][0]['text'])


if __name__ == '__main__':
    unittest.main()
