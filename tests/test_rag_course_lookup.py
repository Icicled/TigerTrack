"""Regression tests: actual extracted catalog records plus synthetic edge cases."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from src.rag.course_lookup import CourseLookup, normalize_code, requirement_evidence

# Source: previously validated 2026-2027 catalog previews (not production data).
FIXTURES = [{'chunk_id': 'b21c811ef23ff9d4d50f6083b0ce877314083a6e4d103f18df7e6db615a0aab0',
  'text': 'CIS\xa0211 FUNDAMENTALS OF\n'
          'INFORMATION SYSTEMS & TECHNOLOGY\n'
          '(3)\n'
          "An introduction to information systems and technology in today's\n"
          'organizations. Topics include hardware, software and communications\n'
          'fundamentals, systems development, information management, work\n'
          'force considerations, and related societal, legal, and ethical issues.',
  'metadata': {'catalog_year': '2026-2027',
               'source_file': '2026-27_undergrad.pdf',
               'document_type': 'course_descriptions',
               'program': 'University-wide',
               'section': 'Course Descriptions',
               'manifest_row': 33,
               'pdf_page': 566,
               'manifest_page': 566,
               'catalog_page': 566,
               'course_code': 'CIS 211',
               'course_title': 'FUNDAMENTALS OF INFORMATION SYSTEMS & TECHNOLOGY',
               'units': '3',
               'pdf_pages': [566],
               'catalog_pages': [566],
               'pdf_end_page': 566,
               'catalog_end_page': 566,
               'chunk_number': 1,
               'chunking_strategy': 'course_record'}},
 {'chunk_id': 'efb0c2f5cf56fa0811a55b8e9d486cd6b39f71f81c29238259211cb7055200b4',
  'text': 'CIS\xa0334 DATA ORGANIZATION (3)\n'
          'Information abstraction, representation and organization, including\n'
          'realization of data and the logic to manipulate it, concepts of levels\n'
          'of abstraction, and information organization, particularly within\n'
          'organization. Not open to students who successfully completed COSC\n'
          '336. Prerequisite: COSC 237.',
  'metadata': {'catalog_year': '2026-2027',
               'source_file': '2026-27_undergrad.pdf',
               'document_type': 'course_descriptions',
               'program': 'University-wide',
               'section': 'Course Descriptions',
               'manifest_row': 33,
               'pdf_page': 566,
               'manifest_page': 566,
               'catalog_page': 566,
               'course_code': 'CIS 334',
               'course_title': 'DATA ORGANIZATION',
               'units': '3',
               'pdf_pages': [566],
               'catalog_pages': [566],
               'pdf_end_page': 566,
               'catalog_end_page': 566,
               'chunk_number': 1,
               'chunking_strategy': 'course_record'}},
 {'chunk_id': '4a4004b424a5b3c9170779cf6a85dd6755d56caedb354cf9d48bba1f17b10d03',
  'text': 'CIS\xa0379 SYSTEMS ANALYSIS AND DESIGN\n'
          '(3)\n'
          'Guides students through the stages of the evolution of data processing\n'
          'systems, including analyses of present information flow, system\n'
          'speciﬁcations, equipment selection, and implementation of the system\n'
          'to provide an understanding of the skills and knowledge needed for\n'
          'effective use of data processing equipment in meeting information\n'
          'needs. Prerequisites: CIS 211 and COSC 237; MATH 263 (may be taken\n'
          'concurrently).',
  'metadata': {'catalog_year': '2026-2027',
               'source_file': '2026-27_undergrad.pdf',
               'document_type': 'course_descriptions',
               'program': 'University-wide',
               'section': 'Course Descriptions',
               'manifest_row': 33,
               'pdf_page': 566,
               'manifest_page': 566,
               'catalog_page': 566,
               'course_code': 'CIS 379',
               'course_title': 'SYSTEMS ANALYSIS AND DESIGN',
               'units': '3',
               'pdf_pages': [566],
               'catalog_pages': [566],
               'pdf_end_page': 566,
               'catalog_end_page': 566,
               'chunk_number': 1,
               'chunking_strategy': 'course_record'}},
 {'chunk_id': '819cf3c63fe5e66b719eb877a635e1fbb36dce64c92cf370caaaa44ee8d2c3d6',
  'text': 'CIS\xa0495 INDEPENDENT STUDY IN\n'
          'COMPUTER INFORMATION SYSTEMS (3)\n'
          'Directed study in selected areas of Computer Information Systems for\n'
          'which there is no regular course offered. The use of a proposal and well-\n'
          'deﬁned objectives as well as a formal paper or project report are required.\n'
          'Prerequisites: senior standing in CIS and consent of department.',
  'metadata': {'catalog_year': '2026-2027',
               'source_file': '2026-27_undergrad.pdf',
               'document_type': 'course_descriptions',
               'program': 'University-wide',
               'section': 'Course Descriptions',
               'manifest_row': 33,
               'pdf_page': 567,
               'manifest_page': 567,
               'catalog_page': 567,
               'course_code': 'CIS 495',
               'course_title': 'INDEPENDENT STUDY IN COMPUTER INFORMATION SYSTEMS',
               'units': '3',
               'pdf_pages': [567],
               'catalog_pages': [567],
               'pdf_end_page': 567,
               'catalog_end_page': 567,
               'chunk_number': 1,
               'chunking_strategy': 'course_record'}},
 {'chunk_id': '0e0f81eeb63588fefba55c27dbe4a1f426ef340f312c9a153f48b3c59b14c137',
  'text': 'COSC\xa0237 INTRODUCTION TO COMPUTER\n'
          'SCIENCE II (4)\n'
          'Development of programming and problem-solving skills, with a focus\n'
          'on object-oriented programming and design. Students will design\n'
          'and develop programs using encapsulation and information hiding,\n'
          'inheritance, polymorphism, and generics. Introduction to data structures\n'
          'and their implementations (lists, stacks, queues, and trees), recursion,\n'
          'and searching and sorting algorithms. Includes two laboratory hours per\n'
          'week. Prerequisites: COSC 236; MATH 211 or MATH 273.',
  'metadata': {'catalog_year': '2026-2027',
               'source_file': '2026-27_undergrad.pdf',
               'document_type': 'course_descriptions',
               'program': 'University-wide',
               'section': 'Course Descriptions',
               'manifest_row': 33,
               'pdf_page': 568,
               'manifest_page': 568,
               'catalog_page': 568,
               'course_code': 'COSC 237',
               'course_title': 'INTRODUCTION TO COMPUTER SCIENCE II',
               'units': '4',
               'pdf_pages': [568],
               'catalog_pages': [568],
               'pdf_end_page': 568,
               'catalog_end_page': 568,
               'chunk_number': 1,
               'chunking_strategy': 'course_record'}},
 {'chunk_id': 'e4147f310752fb115514d2fc2935083ad219c5aeee327570face103239cdd78e',
  'text': 'MATH\xa0211 CALCULUS FOR APPLICATIONS\n'
          '(3)\n'
          'Intended primarily for students in biology, business, economics,\n'
          'psychology and the social sciences. Elements of differential and integral\n'
          'calculus from an intuitive standpoint with emphasis on the use of\n'
          'calculus in the above ﬁelds. Exponential and logarithmic functions,\n'
          'partial derivatives included. Not open to mathematics majors or minors.\n'
          'Prerequisite: qualifying score on the Math Placement Test or MATH 115\n'
          '(recommended) or MATH 119. Core: Mathematics.',
  'metadata': {'catalog_year': '2026-2027',
               'source_file': '2026-27_undergrad.pdf',
               'document_type': 'course_descriptions',
               'program': 'University-wide',
               'section': 'Course Descriptions',
               'manifest_row': 33,
               'pdf_page': 659,
               'manifest_page': 659,
               'catalog_page': 659,
               'course_code': 'MATH 211',
               'course_title': 'CALCULUS FOR APPLICATIONS',
               'units': '3',
               'pdf_pages': [659],
               'catalog_pages': [659],
               'pdf_end_page': 659,
               'catalog_end_page': 659,
               'chunk_number': 1,
               'chunking_strategy': 'course_record'}},
 {'chunk_id': '30ff52a19626f0b6fb7e776b4ac788b87c0d17d42194f746cac061a126df0e0d',
  'text': 'ITEC\xa0231 FUNDAMENTALS OF WEB\n'
          'TECHNOLOGIES (3)\n'
          'Introduction to web systems and technologies, including the\n'
          'fundamentals of design, implementation, and evaluation of web-based\n'
          'applications including related software, databases, interfaces, and digital\n'
          'media. Social, ethical, and security issues related to web-based systems\n'
          'are also explored. Prerequisites: CIS 211 and (COSC 236 or ITEC 236).',
  'metadata': {'catalog_year': '2026-2027',
               'source_file': '2026-27_undergrad.pdf',
               'document_type': 'course_descriptions',
               'program': 'University-wide',
               'section': 'Course Descriptions',
               'manifest_row': 33,
               'pdf_page': 634,
               'manifest_page': 634,
               'catalog_page': 634,
               'course_code': 'ITEC 231',
               'course_title': 'FUNDAMENTALS OF WEB TECHNOLOGIES',
               'units': '3',
               'pdf_pages': [634],
               'catalog_pages': [634],
               'pdf_end_page': 634,
               'catalog_end_page': 634,
               'chunk_number': 1,
               'chunking_strategy': 'course_record'}},
 {'chunk_id': '0bcd14e6d147624243ee7b9f6697a9588d30397530a709d01080d9a225a3af0f',
  'text': 'ITEC\xa0236 xx FUNDAMENTALS OF\n'
          'PROGRAMMING (4)\n'
          'Introduces programming through problem-solving, algorithm\n'
          'development, and computer programming. Selected topics in computer\n'
          'science are introduced through programming projects using the Python\n'
          'programming language. Prerequisites: COSC 175 and MATH 115 or\n'
          'higher.',
  'metadata': {'catalog_year': '2026-2027',
               'source_file': '2026-27_undergrad.pdf',
               'document_type': 'course_descriptions',
               'program': 'University-wide',
               'section': 'Course Descriptions',
               'manifest_row': 33,
               'pdf_page': 634,
               'manifest_page': 634,
               'catalog_page': 634,
               'course_code': 'ITEC 236',
               'course_title': 'xx FUNDAMENTALS OF PROGRAMMING',
               'units': '4',
               'pdf_pages': [634],
               'catalog_pages': [634],
               'pdf_end_page': 634,
               'catalog_end_page': 634,
               'chunk_number': 1,
               'chunking_strategy': 'course_record'}},
 {'chunk_id': 'e9f4cbb19db478dbb0904dbef0443a9a40dd0daa49853dc0945f29d756216024',
  'text': 'ITEC\xa0T45 SCRIPTING LANGUAGES (3)',
  'metadata': {'catalog_year': '2026-2027',
               'source_file': '2026-27_undergrad.pdf',
               'document_type': 'course_descriptions',
               'program': 'University-wide',
               'section': 'Course Descriptions',
               'manifest_row': 33,
               'pdf_page': 634,
               'manifest_page': 634,
               'catalog_page': 634,
               'course_code': 'ITEC T45',
               'course_title': 'SCRIPTING LANGUAGES',
               'units': '3',
               'pdf_pages': [634],
               'catalog_pages': [634],
               'pdf_end_page': 634,
               'catalog_end_page': 634,
               'chunk_number': 1,
               'chunking_strategy': 'course_record',
               'description_present': False}},
 {'chunk_id': 'cf1e3643475827934cb3fc0e7d654683f7dd1f564b458b1d30f7e9e0981a2620',
  'text': 'ANTH\xa0LLE ANTH LOWER-LEVEL ELECTIVE\n(1-4)',
  'metadata': {'catalog_year': '2026-2027',
               'source_file': '2026-27_undergrad.pdf',
               'document_type': 'course_descriptions',
               'program': 'University-wide',
               'section': 'Course Descriptions',
               'manifest_row': 33,
               'pdf_page': 530,
               'manifest_page': 530,
               'catalog_page': 530,
               'course_code': 'ANTH LLE',
               'course_title': 'ANTH LOWER-LEVEL ELECTIVE',
               'units': '1-4',
               'pdf_pages': [530],
               'catalog_pages': [530],
               'pdf_end_page': 530,
               'catalog_end_page': 530,
               'chunk_number': 1,
               'chunking_strategy': 'course_record',
               'record_kind': 'elective_designation',
               'elective_level': 'lower',
               'description_present': False}},
 {'chunk_id': '3b489e96e403018f6c538c6c8e958f1e87f0f1403db14fd9602b0e62878b1965',
  'text': 'LING\xa0ULE LING UPPER-LEVEL ELECTIVE\n(1-6)',
  'metadata': {'catalog_year': '2026-2027',
               'source_file': '2026-27_undergrad.pdf',
               'document_type': 'course_descriptions',
               'program': 'University-wide',
               'section': 'Course Descriptions',
               'manifest_row': 33,
               'pdf_page': 650,
               'manifest_page': 650,
               'catalog_page': 650,
               'course_code': 'LING ULE',
               'course_title': 'LING UPPER-LEVEL ELECTIVE',
               'units': '1-6',
               'pdf_pages': [650],
               'catalog_pages': [650],
               'pdf_end_page': 650,
               'catalog_end_page': 650,
               'chunk_number': 1,
               'chunking_strategy': 'course_record',
               'record_kind': 'elective_designation',
               'elective_level': 'upper',
               'description_present': False}},
 {'chunk_id': '21f9c6a407f5ed1c46e1b47b04c092d181109a1829072dc05585bda1a6679d43',
  'text': 'LIBR\xa0474 ADDRESSING HISTORICAL\n'
          "SILENCES: ORAL HISTORY AND TU'S\n"
          'HISTORY (3)\n'
          'Examination and application of oral history as a research methodology\n'
          'to ﬁll historical silences and create a more inclusive community history\n'
          'and memory. Introduction to archival practice, including building trust,\n'
          'documenting difﬁcult topics, and describing non-textual historical\n'
          'records. Prerequisites: 3 units in HIST.',
  'metadata': {'catalog_year': '2026-2027',
               'source_file': '2026-27_undergrad.pdf',
               'document_type': 'course_descriptions',
               'program': 'University-wide',
               'section': 'Course Descriptions',
               'manifest_row': 33,
               'pdf_page': 650,
               'manifest_page': 650,
               'catalog_page': 650,
               'course_code': 'LIBR 474',
               'course_title': "ADDRESSING HISTORICAL SILENCES: ORAL HISTORY AND TU'S HISTORY",
               'units': '3',
               'pdf_pages': [650],
               'catalog_pages': [650],
               'pdf_end_page': 650,
               'catalog_end_page': 650,
               'chunk_number': 1,
               'chunking_strategy': 'course_record'}}]


class TestCourseLookup(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'chunks.json'
        self.records = copy.deepcopy(FIXTURES)
        self.service = self.load()

    def load(self):
        self.path.write_text(json.dumps({'chunks': self.records}), encoding='utf-8')
        return CourseLookup(self.path)

    def lookup(self, code, **kwargs):
        return self.service.lookup(code, **kwargs)

    def evidence(self, code):
        return self.lookup(code)['requirement_evidence']

    def test_exact_code_and_provenance(self):
        result = self.lookup('CIS 334')
        self.assertEqual(result['status'], 'COURSE_FOUND')
        self.assertEqual(result['record'], next(r for r in FIXTURES
                         if r['metadata']['course_code'] == 'CIS 334'))
        self.assertIn('Not open to students', result['record']['text'])
        self.assertEqual(self.evidence('CIS 334')['prerequisites'][0]['text'], 'COSC 237.')

    def test_normalization(self):
        for value in ['cis334', ' cis 334 ', 'CIS\u00a0334', 'cis\t334']:
            self.assertEqual(self.lookup(value)['course_code'], 'CIS 334')
            self.assertEqual(self.lookup(value)['status'], 'COURSE_FOUND')
        self.assertEqual(normalize_code('chem 333l'), 'CHEM 333L')

    def test_invalid_code(self):
        for value in ['CIS', 'CIS 33', 'What is CIS 334?', 'CIS 334 495', None]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_code(value)

    def test_unknown_code(self):
        self.assertEqual(self.lookup('ZZZZ 999')['status'], 'COURSE_NOT_FOUND')

    def test_historical_year_never_falls_back(self):
        result = self.lookup('CIS 334', catalog_year='2022-2023')
        self.assertEqual(result['status'], 'NO_CATALOG_COVERAGE')
        self.assertIsNone(result['record'])

    def test_year_normalization_and_validation(self):
        self.assertEqual(self.lookup('CIS 334', catalog_year='2026–2027')['status'], 'COURSE_FOUND')
        with self.assertRaises(ValueError):
            self.lookup('CIS 334', catalog_year='2026-2028')

    def test_compound_conditions_preserved(self):
        self.assertEqual(self.evidence('COSC 237')['prerequisites'][0]['text'],
                         'COSC 236; MATH 211 or MATH 273.')
        self.assertEqual(self.evidence('ITEC 231')['prerequisites'][0]['text'],
                         'CIS 211 and (COSC 236 or ITEC 236).')
        self.assertEqual(self.evidence('ITEC 236')['prerequisites'][0]['text'],
                         'COSC 175 and MATH 115 or higher.')

    def test_concurrent_condition_and_consent(self):
        self.assertEqual(self.evidence('CIS 379')['prerequisites'][0]['text'],
                         'CIS 211 and COSC 237; MATH 263 (may be taken concurrently).')
        self.assertEqual(self.evidence('CIS 495')['prerequisites'][0]['text'],
                         'senior standing in CIS and consent of department.')

    def test_placement_and_core_boundary(self):
        self.assertEqual(self.evidence('MATH 211')['prerequisites'][0]['text'],
                         'qualifying score on the Math Placement Test or MATH 115 (recommended) or MATH 119.')

    def test_missing_label_not_no_prerequisites(self):
        evidence = self.evidence('CIS 211')
        self.assertEqual(evidence['status'], 'NO_EXPLICIT_LABEL_FOUND')
        self.assertEqual(evidence['prerequisites'], [])

    def test_heading_only(self):
        self.assertEqual(self.evidence('ITEC T45')['status'], 'DESCRIPTION_UNAVAILABLE')

    def test_elective_designation(self):
        for code in ['ANTH LLE', 'LING ULE']:
            self.assertEqual(self.evidence(code)['status'], 'ELECTIVE_DESIGNATION')

    def test_separate_corequisite_and_decimal_grade(self):
        # Synthetic edge case, not an assertion about an actual Towson course.
        record = {'metadata': {}, 'text': 'Prerequisite: MATH 115 with a 2.00 or higher. '
                  'Co-requisite: COSC 236. Core: Mathematics.'}
        evidence = requirement_evidence(record)
        self.assertEqual(evidence['prerequisites'][0]['text'], 'MATH 115 with a 2.00 or higher.')
        self.assertEqual(evidence['corequisites'][0]['text'], 'COSC 236.')

    def test_ignore_non_course_documents(self):
        other = copy.deepcopy(self.records[0])
        other['metadata']['document_type'] = 'is_major_requirements'
        self.records.append(other)
        self.assertEqual(self.load().audit()['total_course_records'], len(FIXTURES))

    def test_duplicate_course_record_rejected(self):
        self.records.append(copy.deepcopy(self.records[0]))
        with self.assertRaisesRegex(ValueError, 'Duplicate course record'):
            self.load()

    def test_empty_corpus_rejected(self):
        self.records = []
        with self.assertRaisesRegex(ValueError, 'No course descriptions'):
            self.load()

    def test_audit_and_read_only_lookup(self):
        before = self.path.read_bytes()
        audit = self.service.audit()
        self.assertEqual(audit['total_course_records'], len(FIXTURES))
        self.assertEqual(sum(audit['requirement_evidence_status_counts'].values()), len(FIXTURES))
        result = self.lookup('CIS 334')
        result['record']['text'] = 'changed'
        self.assertNotEqual(self.lookup('CIS 334')['record']['text'], 'changed')
        self.assertEqual(self.path.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
