"""Offline synthetic tests: no Gemini requests or real student data."""
import json
import csv
import tempfile
import unittest
from pathlib import Path
import numpy as np
from openpyxl import Workbook
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from src.rag.config import DIMENSIONS
from src.rag.ingest import extract_catalogs, split_text, read_manifest
from src.rag.index import build_index
from src.rag.retriever import retrieve


def make_pdf(path, lines):
    writer = PdfWriter()
    for text in lines:
        page = writer.add_blank_page(width=612, height=792)
        font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): font})})
        stream = DecodedStreamObject()
        stream.set_data(f'BT /F1 12 Tf 40 700 Td ({text}) Tj ET'.encode())
        page[NameObject('/Contents')] = writer._add_object(stream)
    writer.write(path)


def fake_embed(texts, *, task, model, dimensions):
    out = np.zeros((len(texts), dimensions), dtype=np.float32)
    for i, text in enumerate(texts):
        out[i, 0 if 'systems' in text.lower() else 1] = 1
    return out


class TestPipeline(unittest.TestCase):
    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            make_pdf(root / 'old.pdf', ['cover', 'Systems historical requirement', 'unrelated'])
            make_pdf(root / 'new.pdf', ['Systems current requirement', 'Business current requirement'])
            book = Workbook()
            ws = book.active
            ws.title = 'catalog_sections'
            ws.append(['catalog_year','source_file','start_page','end_page','document_type','program','section','pdf_page_offset'])
            ws.append(['2022-23','old.pdf',1,1,'degree_requirements','Information Systems','Major in Information Systems',1])
            ws.append(['2026-2027','new.pdf',1,2,'degree_requirements','Information Systems','Major in Information Systems',0])
            ws.append(['2026-2027','new.pdf',None,None,'academic_policy',None,'Catalog Selection',0])
            manifest = root/'manifest.xlsx'
            book.save(manifest)
            result = extract_catalogs(manifest, root, 'printed')
            self.assertEqual(len(result['chunks']), 3)
            self.assertEqual(len(result['skipped_rows']), 1)
            self.assertEqual(result['chunks'][0]['metadata']['pdf_page'], 2)
            self.assertEqual(result['chunks'][0]['metadata']['catalog_page'], 1)
            preview = extract_catalogs(manifest, root, 'printed', preview=True)
            self.assertIn('historical', preview['previews'][0]['text_preview'])
            chunks_path, index_path = root/'chunks.json', root/'index.npz'
            chunks_path.write_text(json.dumps(result), encoding='utf-8')
            build_index(chunks_path, index_path, batch_size=2, embedder=fake_embed)
            old = retrieve('systems', catalog_year='2022-2023', index_path=index_path, embedder=fake_embed)
            self.assertEqual(len(old['matches']), 1)
            self.assertIn('historical', old['matches'][0]['text'])
            new = retrieve('systems', catalog_year='2026-2027', index_path=index_path, embedder=fake_embed, k=1)
            self.assertIn('Systems current', new['matches'][0]['text'])
            no = retrieve('systems', catalog_year='2026-2027', document_type='academic_policy', index_path=index_path, embedder=fake_embed)
            self.assertEqual(no['status'], 'NO_INDEXED_COVERAGE')
            self.assertEqual(no['matches'], [])
            def fail(*a, **k):
                raise RuntimeError('synthetic embedding failure')
            original = index_path.read_bytes()
            with self.assertRaises(RuntimeError):
                build_index(chunks_path, index_path, embedder=fail)
            self.assertEqual(original, index_path.read_bytes())

    def test_csv_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            make_pdf(root / 'old.pdf', ['cover', 'Systems historical requirement'])
            manifest = root / 'catalog_sections.csv'
            with manifest.open('w', encoding='utf-8-sig', newline='') as file:
                writer = csv.writer(file)
                writer.writerow(['catalog_year','source_file','start_page','end_page','document_type','program','section','pdf_page_offset'])
                writer.writerow(['2022-23','old.pdf',1,1,'degree_requirements','Information Systems','Major in Information Systems',1])
                writer.writerow(['2022-23','old.pdf','','','core_requirements','','Core Curriculum',''])
                writer.writerow([''] * 8)
            rows, skipped = read_manifest(manifest)
            self.assertEqual(len(rows), 1)
            self.assertEqual(len(skipped), 1)
            result = extract_catalogs(manifest, root, 'printed')
            self.assertEqual(len(result['chunks']), 1)
            self.assertEqual(result['chunks'][0]['metadata']['pdf_page'], 2)
            self.assertIn('historical', result['chunks'][0]['text'])

    def test_split(self):
        parts = list(split_text('abc def ghi jkl mno pqr stu', size=10, overlap=2))
        self.assertTrue(all(0 < len(part) <= 10 for part in parts))
        self.assertTrue(parts[-1].endswith('stu'))

if __name__ == '__main__':
    unittest.main()
