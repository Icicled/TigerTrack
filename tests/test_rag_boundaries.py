"""Offline section-boundary regression tests. No API requests."""
import csv
import tempfile
import unittest
from pathlib import Path
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from src.rag.ingest import read_manifest, remove_running_margins, select_section_pages

START = 'Major in Information Systems'
END = 'Major in Information Technology'


def make_pdf(path, pages):
    writer = PdfWriter()
    for lines in pages:
        page = writer.add_blank_page(width=612, height=792)
        font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),
            NameObject('/Subtype'): NameObject('/Type1'),
            NameObject('/BaseFont'): NameObject('/Helvetica')})
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'):
            DictionaryObject({NameObject('/F1'): font})})
        stream = DecodedStreamObject()
        commands = ['BT /F1 12 Tf 40 740 Td 18 TL']
        for i, line in enumerate(lines):
            line = line.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
            commands.append(('T* ' if i else '') + f'({line}) Tj')
        commands.append('ET')
        stream.set_data('\n'.join(commands).encode('ascii'))
        page[NameObject('/Contents')] = writer._add_object(stream)
    writer.write(path)


class TestBoundaries(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.row = dict(manifest_row=2, catalog_year='2022-2023', source_file='catalog.pdf',
                        start_page=1, end_page=2, pdf_page_offset=1,
                        document_type='degree_requirements', program='Information Systems',
                        section=START, start_marker=START, end_marker=END)

    def extract(self, pages, preview=False, **updates):
        row = {**self.row, **updates}
        path = self.root / 'catalog.pdf'
        make_pdf(path, pages)
        with path.open('rb') as file:
            return select_section_pages(PdfReader(file), row, 'printed', preview)

    def test_shared_final_page(self):
        pages = [['Cover'], ['1 Major in Computer Science', 'CS material', START, 'IS first'],
                 ['2 Major in Information Technology', 'IS last', END, 'IT material']]
        for preview in (False, True):
            retained, warnings, found = self.extract(pages, preview)
            self.assertTrue(found)
            self.assertEqual(warnings, [])
            self.assertEqual([p[0] for p in retained], [START + '\nIS first', 'IS last'])
            self.assertEqual(retained[0][1]['pdf_page'], 2)
            self.assertEqual(retained[0][1]['catalog_page'], 1)

    def test_end_marker_on_next_unselected_page(self):
        retained, warnings, found = self.extract([
            ['Cover'], ['1 Major in Computer Science', START, 'IS first'],
            ['2 Major in Information Systems', 'IS final paragraph'],
            ['3 Major in Information Technology', END, 'IT material']])
        self.assertFalse(found)
        self.assertEqual(retained[-1][0], 'IS final paragraph')
        self.assertEqual(len(retained), 2)
        self.assertEqual(warnings[0]['code'], 'END_MARKER_NOT_FOUND')

    def test_missing_start_marker_is_error(self):
        with self.assertRaisesRegex(ValueError, 'expected one start heading'):
            self.extract([['Cover'], ['1 Major in Information Systems', 'Continuation only'], ['IS final']])

    def test_blank_markers_extract_full_pages(self):
        retained, warnings, found = self.extract([
            ['Cover'], ['1 Course Descriptions', 'Course Descriptions', 'Course A'],
            ['2 Other subject (TEST)', 'Course B', '2']], start_marker='', end_marker='')
        self.assertEqual([p[0] for p in retained], ['Course Descriptions\nCourse A', 'Course B'])
        self.assertEqual(warnings, [])
        self.assertFalse(found)

    def test_early_end_in_preview(self):
        retained, warnings, found = self.extract([
            ['Cover'], [START, 'IS first', END, 'IT material'], ['Unrelated']], preview=True)
        self.assertTrue(found)
        self.assertEqual(len(retained), 1)
        self.assertEqual(warnings[0]['code'], 'END_MARKER_BEFORE_END_PAGE')

    def test_wrapped_heading_and_optional_start_only(self):
        retained, warnings, found = self.extract([
            ['Cover'], ['Prior material', 'Major in Information', 'Systems', 'IS first'],
            ['2 Major in Information Systems', 'IS last']], end_marker='')
        self.assertEqual(retained[0][0], 'Major in Information\nSystems\nIS first')
        self.assertEqual(warnings, [])
        self.assertFalse(found)

    def test_end_only(self):
        retained, warnings, found = self.extract([
            ['Cover'], ['Content first'], ['Content last', END, 'IT material']], start_marker='')
        self.assertTrue(found)
        self.assertEqual(retained[-1][0], 'Content last')
        self.assertEqual(warnings, [])

    def test_header_formats(self):
        for header in ['354\u00a0 Major in Information Systems', 'Towson University 354',
                       'Undergraduate Catalog 23-24 354', 'UPDATED 21-22 Ugrd 354',
                       'Towson University Undergraduate Catalog 354']:
            self.assertEqual(remove_running_margins(header + '\n' + START + '\nIS material', 354),
                             (START + '\nIS material', 1))

    def test_manifest_marker_columns_and_dynamic_skip(self):
        path = self.root / 'manifest.csv'
        with path.open('w', newline='', encoding='utf-8') as file:
            writer = csv.writer(file)
            writer.writerow(['catalog_year','source_file','start_page','end_page','pdf_page_offset',
                             'start_marker','end_marker','document_type','program','section'])
            writer.writerow(['2022-23','catalog.pdf',1,2,1,START,END,'degree_requirements','IS',START])
            writer.writerow(['2022-23','catalog.pdf','','',1,'','','core_requirements','','Core'])
        rows, skipped = read_manifest(path)
        self.assertEqual(rows[0]['start_marker'], START)
        self.assertEqual(rows[0]['end_marker'], END)
        self.assertEqual(len(skipped), 1)


if __name__ == '__main__':
    unittest.main()
