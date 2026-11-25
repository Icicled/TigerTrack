"""Extract manifest-selected pages. No API calls or model inference."""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import re
import sys
import unicodedata
from contextlib import ExitStack, contextmanager
from collections import Counter
from pathlib import Path
from openpyxl import load_workbook
from pypdf import PdfReader
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from .config import PDF_DIR, MANIFEST_PATH, CHUNKS_FILE, CHUNK_SIZE, CHUNK_OVERLAP

COLUMNS = {'catalog_year', 'source_file', 'start_page', 'end_page',
           'document_type', 'program', 'section'}


def normalize_year(value):
    match = re.fullmatch(r'(20\d{2})\s*[-–—/]\s*(\d{2}|20\d{2})', str(value).strip())
    if not match:
        raise ValueError(f'Invalid catalog year: {value!r}')
    start, end = map(int, match.groups())
    end = end + 2000 if end < 100 else end
    if end != start + 1:
        raise ValueError(f'Invalid catalog range: {value!r}')
    return f'{start}-{end}'


def integer(value, label):
    if isinstance(value, bool):
        raise ValueError(f'{label} must be an integer')
    result = int(value)
    if float(value) != result:
        raise ValueError(f'{label} must be an integer')
    return result


@contextmanager
def manifest_table(path, sheet):
    """Yield header and rows from the CSV manifest or an optional XLSX copy."""
    path = Path(path)
    if path.suffix.lower() == '.csv':
        with path.open(encoding='utf-8-sig', newline='') as file:
            yield csv.reader(file)
    elif path.suffix.lower() == '.xlsx':
        book = load_workbook(path, read_only=True, data_only=True)
        try:
            yield book[sheet].iter_rows(values_only=True)
        finally:
            book.close()
    else:
        raise ValueError('Manifest must be .csv or .xlsx')


def read_manifest(path, sheet='catalog_sections', types=None):
    rows, skipped = [], []
    with manifest_table(path, sheet) as iterator:
        headers = [str(v).strip() if v is not None else '' for v in next(iterator, [])]
        if not COLUMNS.issubset(headers):
            raise ValueError(f'Missing columns: {sorted(COLUMNS - set(headers))}')
        for n, values in enumerate(iterator, 2):
            if not any(v is not None and str(v).strip() for v in values):
                continue
            if len(values) > len(headers) and any(str(v or '').strip() for v in values[len(headers):]):
                raise ValueError(f'Manifest row {n}: more fields than headers')
            row = {key: (value.strip() if isinstance(value, str) else value)
                   for key, value in zip(headers, values)}
            for key in headers:
                row.setdefault(key, None)
            kind = str(row['document_type'] or '').strip().lower()
            if types and kind not in types:
                continue
            if row['start_page'] in (None, '') or row['end_page'] in (None, ''):
                skipped.append({'manifest_row': n, 'reason': 'Missing page range',
                                'section': row['section'], 'catalog_year': row['catalog_year']})
                continue
            start = integer(row['start_page'], 'start_page')
            end = integer(row['end_page'], 'end_page')
            if start < 1 or end < start:
                raise ValueError(f'Manifest row {n}: invalid page range')
            source = str(row['source_file'] or '').strip()
            section = str(row['section'] or '').strip()
            if not source or not kind or not section:
                raise ValueError(f'Manifest row {n}: source_file, document_type and section required')
            offset = row.get('pdf_page_offset')
            rows.append(dict(manifest_row=n, catalog_year=normalize_year(row['catalog_year']),
                             source_file=source, start_page=start, end_page=end,
                             document_type=kind, program=str(row['program'] or '').strip(),
                             section=section, pdf_page_offset=None if offset in (None, '') else integer(offset, 'pdf_page_offset'),
                             start_marker=str(row.get('start_marker') or '').strip(),
                             end_marker=str(row.get('end_marker') or '').strip()))
    return rows, skipped


def physical_page(reader, row, number, basis):
    """Return a 1-based PDF page. Offsets are PDF page minus printed page."""
    if basis == 'pdf':
        if row['pdf_page_offset'] not in (None, 0):
            raise ValueError('Use --page-basis printed for nonzero pdf_page_offset')
        result = number
    elif row['pdf_page_offset'] is not None:
        result = number + row['pdf_page_offset']
    else:
        if '/PageLabels' not in reader.trailer['/Root']:
            raise ValueError('No explicit PDF page labels. Supply pdf_page_offset after visually verifying the PDF.')
        matching = [i + 1 for i, label in enumerate(reader.page_labels) if label == str(number)]
        if len(matching) != 1:
            raise ValueError(f'Printed page {number} has {len(matching)} PDF label matches; supply an offset.')
        result = matching[0]
    if not 1 <= result <= len(reader.pages):
        raise ValueError(f'Page {number} maps outside PDF: {result}')
    return result


def make_splitter(size=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
    if not 0 <= overlap < size:
        raise ValueError('Require 0 <= overlap < chunk size')
    return RecursiveCharacterTextSplitter(
        chunk_size=size, chunk_overlap=overlap,
        separators=['\n\n', '\n', ' ', ''],
        length_function=len, add_start_index=True,
    )


def split_text(text, size=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
    """Compatibility helper for offline tests."""
    yield from make_splitter(size, overlap).split_text(text)


# Only match the observed numbered running-header formats. Never strip an
# unnumbered section heading merely because it equals a manifest marker.
# Both abbreviated (26-27) and full (2022-2023) year ranges occur.
HEADER_YEAR = r'(?:20)?\d{2}\s*[-–—/]\s*(?:20)?\d{2}'
CATALOG_HEADER = re.compile(
    rf'(?:Towson University(?: Undergraduate Catalog)?(?:\s+{HEADER_YEAR})?'
    rf'|Undergraduate(?: Catalog)?(?:\s+{HEADER_YEAR})?'
    rf'|UPDATED\s+{HEADER_YEAR}\s+Ugrd)',
    re.IGNORECASE,
)


def remove_running_margins(text, page_number):
    """Remove numbered text headers/footers at page edges, not body headings.

    This is a conservative text-based heuristic for the catalog formats seen
    in the extraction previews. It does not infer PDF column geometry.
    """
    lines = text.splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    if not lines:
        return '', 0
    removed = 0
    number = re.escape(str(page_number))
    # Examples: '354  Major in Information Systems', '526 Course Descriptions',
    # '732 Women\'s and Gender Studies (WMST)', 'Undergraduate 26-27 361'.
    # Require the actual expected page number and an edge line.
    leading_header = re.compile(rf'^\s*{number}[ \t\u00a0]+[^\W\d_].*$', re.UNICODE)
    trailing_header = re.compile(rf'^\s*(?:{CATALOG_HEADER.pattern})[ \t\u00a0]+{number}\s*$', re.IGNORECASE)
    if leading_header.fullmatch(lines[0]) or trailing_header.fullmatch(lines[0]):
        lines.pop(0)
        removed += 1
    # A bare page number or a known catalog-title/page-number footer.
    if lines and (lines[-1].strip() == str(page_number) or trailing_header.fullmatch(lines[-1])):
        lines.pop()
        removed += 1
    return '\n'.join(lines).strip(), removed


def marker_matches(text, marker):
    """Match a full heading line (including wrapped headings), not a substring.

    Match case-insensitively and tolerate PDF whitespace/line wrapping. Return
    positions in the original text so citations and content stay unchanged.
    """
    if not marker:
        return []
    words = marker.split()
    pattern = r'^[^\S\n]*' + r'\s+'.join(re.escape(word) for word in words) + r'[^\S\n]*$'
    return list(re.finditer(pattern, text, re.IGNORECASE | re.MULTILINE))


def select_section_pages(reader, row, basis, preview=False):
    """Select and trim page documents within the inclusive manifest range.

    A start marker must appear on the first selected page. An end marker is
    searched on every retained page; if absent, the inclusive end_page remains
    the hard limit and a warning is returned for manual verification.
    """
    first, last = row['start_page'], row['end_page']
    start_marker, end_marker = row.get('start_marker', ''), row.get('end_marker', '')
    numbers = range(first, last + 1)
    # A boundary marker can occur on an intermediate page, so preview must scan
    # the entire range when markers are configured. For full-page sections,
    # preserve the original fast endpoint-only preview behavior.
    if preview and not (start_marker or end_marker) and row['document_type'] != 'course_descriptions':
        numbers = sorted({first, last})
    retained, warnings = [], []
    end_found = False
    for number in numbers:
        page = physical_page(reader, row, number, basis)
        raw = reader.pages[page - 1].extract_text() or ''
        if not raw.strip():
            raise ValueError(f'No extractable text: {row["source_file"]}, PDF page {page}. Inspect before indexing.')
        # In printed mode the manifest page is the verified printed number.
        # In PDF mode this is the physical page, so nonmatching printed headers
        # are intentionally left alone rather than guessing an offset.
        text, removed = remove_running_margins(raw, number)
        if number == first and start_marker:
            matches = marker_matches(text, start_marker)
            if len(matches) != 1:
                raise ValueError(
                    f'Manifest row {row["manifest_row"]} ({row["source_file"]}, PDF page {page}): '
                    f'expected one start heading {start_marker!r}, found {len(matches)}. '
                    'Verify the page range, offset, heading, and PDF reading order before indexing.'
                )
            text = text[matches[0].start():].strip()
        if end_marker:
            matches = marker_matches(text, end_marker)
            if matches:
                text = text[:matches[0].start()].strip()
                end_found = True
                if number < last:
                    warnings.append(dict(manifest_row=row['manifest_row'], catalog_year=row['catalog_year'],
                                         section=row['section'], code='END_MARKER_BEFORE_END_PAGE',
                                         message=f'End heading found on manifest page {number}, before end_page {last}. Stopped there.'))
        if text:
            meta = {k: row[k] for k in ('catalog_year', 'source_file', 'document_type', 'program', 'section', 'manifest_row')}
            meta.update(pdf_page=page, manifest_page=number,
                        catalog_page=number if basis == 'printed' else None)
            retained.append((text, meta, removed))
        elif not end_found:
            raise ValueError(f'No retained text: {row["source_file"]}, PDF page {page}. Inspect before indexing.')
        if end_found:
            break
    if not retained:
        raise ValueError(f'Manifest row {row["manifest_row"]}: section contains no retained text')
    if end_marker and not end_found:
        warnings.append(dict(manifest_row=row['manifest_row'], catalog_year=row['catalog_year'],
                             section=row['section'], code='END_MARKER_NOT_FOUND',
                             message=f'End heading {end_marker!r} not found in selected range. Retained through end_page {last}; verify the boundary.'))
    return retained, warnings, end_found



# Course headings usually use uppercase titles, but the source also has
# title-case exceptions. A nonbreaking space between the subject and number
# is an additional heading signal in the Towson PDF, not proof by itself.
# Match only the heading, not course codes mentioned in prerequisite prose.
ELECTIVE_DESIGNATIONS = frozenset({'LLE', 'ULE'})
COURSE_NUMBER = r'(?:\d{3}[A-Z]?|[A-Z]\d{2}|LLE|ULE)'
COURSE_START = re.compile(rf'^\s*([A-Z]{{2,6}})\s*({COURSE_NUMBER})\s+(.+)$')
PDF_HEADING_START = re.compile(rf'^\s*[A-Z]{{2,6}}[\u00a0\u202f]+{COURSE_NUMBER}\s+')
UNIT_NUMBER = r'\d+(?:\.\d+)?'
UNIT_PATTERN = rf'\(\s*{UNIT_NUMBER}(?:\s*[-–—,/]\s*{UNIT_NUMBER})*\s*\)'
UNIT_END = re.compile(UNIT_PATTERN + r'\s*$')
INLINE_UNITS = re.compile(UNIT_PATTERN)
# Code-only continuation lines in prerequisites are not course titles.
COURSE_REFERENCE = re.compile(
    rf'[A-Z]{{2,6}}\s+{COURSE_NUMBER}(?:[\s&/,;\[\]()]+[A-Z]{{2,6}}\s+{COURSE_NUMBER})*[\s\]\).,;]*'
)
SUBJECT_HEADING = re.compile(r'^\s*[^\W\d_][^.!?]*\(([A-Z]{2,6}(?:\s*/\s*[A-Z]{2,6})*)\)\s*$')


def normalized_line(text):
    return unicodedata.normalize('NFKC', text).strip()


_TITLE_CONNECTORS = frozenset('a an and as at by for from in into of on or the to with without'.split())


def title_case_words(text):
    """Conservative title-case signal; not a general prose classifier."""
    words = re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)*", text)
    return (bool(words) and any(w[0].isupper() for w in words)
            and all(w[0].isupper() or w in _TITLE_CONNECTORS for w in words))


def title_style(text, mixed_case_allowed):
    if text.isupper():
        return True
    if not mixed_case_allowed:
        return False
    if title_case_words(text):
        return True
    # Some official headings have a short lowercase prefix before an otherwise
    # uppercase title. Keep the prefix, rather than silently editing source text.
    return bool(re.match(r'^[a-z]{1,3}\s+[A-Z]', text) and
                text.split(maxsplit=1)[1].isupper())


def course_heading_at(lines, i):
    """Return (course code, title, units, exclusive end-line index) or None.

    A heading may wrap across up to six lines, including a PDF page break.
    Normalization is used for matching only; stored source text is preserved.
    """
    match = COURSE_START.fullmatch(normalized_line(lines[i][0]))
    if not match:
        return None
    prefix, number, title_part = match.groups()
    mixed_case_allowed = bool(PDF_HEADING_START.match(lines[i][0]))
    parts = [title_part]
    for j in range(i, min(len(lines), i + 6)):
        if j > i:
            next_line = normalized_line(lines[j][0])
            if not next_line or COURSE_START.fullmatch(next_line):
                break
            parts.append(next_line)
        title = ' '.join(parts)
        # Allow title case only with the source-specific spacing signal.
        # A code at the beginning of ordinary prerequisite prose is not enough.
        if not title_style(title, mixed_case_allowed):
            break
        units = UNIT_END.search(title)
        if units:
            name = title[:units.start()].strip()
            if not name or not any(c.isalpha() for c in name):
                return None
            return f'{prefix} {number}', name, units.group().strip()[1:-1].strip(), j + 1
    return None


def course_documents(retained):
    """Build one LangChain Document per course, retaining page provenance.

    Input is the ordered, cleaned page sequence for one manifest row. A course
    stays open until a new heading or a recognized subject boundary occurs.
    The introductory course list is not embedded as an individual course.
    """
    lines = []
    for text, meta, _ in retained:
        for line in text.splitlines():
            if not line.strip():
                continue
            # A pending source-style heading can have wrapped mixed-case title text.
            # Only inspect the preceding few lines, stopping at another code or units.
            mixed_case_context = bool(PDF_HEADING_START.match(line))
            if not mixed_case_context and not COURSE_START.fullmatch(normalized_line(line)):
                for previous, _ in reversed(lines[-5:]):
                    if UNIT_END.search(normalized_line(previous)):
                        break
                    if COURSE_START.fullmatch(normalized_line(previous)):
                        mixed_case_context = bool(PDF_HEADING_START.match(previous))
                        break
                    if not title_style(normalized_line(previous), True):
                        break
            # Some PDF headings join the units directly to the description,
            # including the final line of a wrapped heading: STUDIES (3)Advanced...
            # or a standalone unit line: (3)Creative activities...
            for units in INLINE_UNITS.finditer(line):
                before = normalized_line(line[:units.start()])
                after = line[units.end():].strip()
                # A wrapped title can end with digits only (e.g. 1798 or
                # 1865 - 1950). isupper() is False for such lines.
                title_before = COURSE_START.fullmatch(before)
                title_part = title_before.group(3) if title_before else before
                title_signal = (not any(c.islower() for c in before)
                                or title_style(title_part, mixed_case_context))
                if title_signal and after and any(c.islower() for c in after):
                    lines.append((line[:units.end()], meta))
                    lines.append((line[units.end():].lstrip(), meta))
                    break
            else:
                lines.append((line, meta))
    headings = {}
    i = 0
    while i < len(lines):
        heading = course_heading_at(lines, i)
        if heading:
            headings[i] = heading
            i = heading[3]
        else:
            i += 1
    if not headings:
        raise ValueError('No course headings found in course_descriptions. Inspect PDF text and heading format before indexing.')

    # Subject labels (e.g. Computer Science (COSC)) can separate courses.
    # Only recognize one if the immediately following heading uses that prefix.
    # This avoids interpreting ordinary parenthetical text as a boundary.
    subject_lines = set()
    for i in headings:
        label_end = i
        if i and normalized_line(lines[i - 1][0]).casefold() == 'courses':
            label_end -= 1
        # Try up to four wrapped label lines. Match the shortest complete label
        # with the next course's subject among its slash-separated codes.
        for label in range(label_end - 1, max(-1, label_end - 5), -1):
            if label in headings:
                break
            text = ' '.join(normalized_line(t) for t, _ in lines[label:label_end])
            match = SUBJECT_HEADING.fullmatch(text)
            if match and headings[i][0].split()[0] in re.split(r'\s*/\s*', match.group(1)):
                subject_lines.update(range(label, i))
                break

    documents, warnings = [], []
    current = None
    entries = []
    seen = set()
    preamble_lines = 0

    def finish():
        if current is None:
            return
        code, title, units, heading_end = current
        if not entries:
            return
        meta = dict(entries[0][1])
        pdf_pages = list(dict.fromkeys(m['pdf_page'] for _, m in entries))
        catalog_pages = list(dict.fromkeys(m['catalog_page'] for _, m in entries if m['catalog_page'] is not None))
        meta.update(course_code=code, course_title=title, units=units,
                    pdf_pages=pdf_pages, catalog_pages=catalog_pages,
                    pdf_end_page=pdf_pages[-1],
                    catalog_end_page=catalog_pages[-1] if catalog_pages else None,
                    chunk_number=1, chunking_strategy='course_record')
        if code in seen:
            warnings.append({'code': 'DUPLICATE_COURSE_CODE', 'course_code': code,
                             'pdf_page': meta['pdf_page'], 'message': 'Multiple records retained; inspect before using exact course lookup.'})
        seen.add(code)
        if code.split()[1] in ELECTIVE_DESIGNATIONS:
            meta['record_kind'] = 'elective_designation'
            meta['elective_level'] = 'lower' if code.endswith(' LLE') else 'upper'
        if len(entries) <= heading_end:
            meta['description_present'] = False
            warnings.append({'code': 'EMPTY_COURSE_BODY', 'course_code': code,
                             'pdf_page': meta['pdf_page'], 'message': 'Course heading has no following description; inspect source.'})
        documents.append(Document(page_content='\n'.join(t for t, _ in entries).strip(), metadata=meta))

    i = 0
    while i < len(lines):
        if i in headings:
            finish()
            code, title, units, end = headings[i]
            current = (code, title, units, end-i)
            entries = list(lines[i:end])
            i = end
            continue
        if i in subject_lines:
            finish()
            current = None
            entries = []
        elif current is not None:
            entries.append(lines[i])
        else:
            preamble_lines += 1
        # Audit unconsumed source-style code lines regardless of title case,
        # including lines outside an active course. Ordinary uppercase code
        # references still use the previous conservative warning rule.
        raw_line = lines[i][0]
        candidate = COURSE_START.fullmatch(normalized_line(raw_line))
        if (candidate and (PDF_HEADING_START.match(raw_line)
                           or (current is not None and candidate.group(3).isupper()))
                and not COURSE_REFERENCE.fullmatch(normalized_line(raw_line))):
            warnings.append({'code': 'UNRECOGNIZED_COURSE_HEADING',
                             'pdf_page': lines[i][1]['pdf_page'],
                             'text': raw_line[:250],
                             'message': 'Possible unsupported heading format; inspect before indexing.'})
        i += 1
    finish()
    return documents, warnings, preamble_lines


def serialize_chunk(doc):
    metadata = doc.metadata
    key = json.dumps([metadata, doc.page_content], sort_keys=True, ensure_ascii=False)
    return {'chunk_id': hashlib.sha256(key.encode()).hexdigest(),
            'text': doc.page_content, 'metadata': metadata}


def source_inventory_audit(retained, documents):
    """Compare parsed records with a separate, broad source-style code scan.

    Candidates may be references rather than headings. This is a diagnostic,
    not an authoritative course count; ordinary-space headings may be absent.
    """
    candidates = []
    for text, meta, _ in retained:
        for line in text.splitlines():
            match = re.match(r'^\s*([A-Z]{2,6})[\u00a0\u202f]+([A-Z0-9]{3,4})\s+(.+)', line)
            if match and any(c.isalpha() for c in match.group(3)):
                candidates.append({'course_code': f'{match.group(1)} {match.group(2)}',
                                   'pdf_page': meta['pdf_page'], 'text': line.strip()})
    available = Counter((d.metadata['course_code'], d.metadata['pdf_page']) for d in documents)
    unmatched = []
    for candidate in candidates:
        key = (candidate['course_code'], candidate['pdf_page'])
        if available[key]:
            available[key] -= 1
        else:
            unmatched.append(candidate)
    return {'source_style_candidate_count': len(candidates),
            'unmatched_source_style_candidates': unmatched,
            'unmatched_source_style_candidate_count': len(unmatched)}


def course_preview(documents, requested_codes):
    """Show full selected records and an audit of total/duplicate coverage."""
    codes = [d.metadata['course_code'] for d in documents]
    if requested_codes:
        selected = [d for d in documents if d.metadata['course_code'] in requested_codes]
    else:
        # Include endpoint records and all cross-page records for audit.
        selected = [documents[0], documents[-1]]
        selected.extend(d for d in documents if len(d.metadata['pdf_pages']) > 1)
    unique = {id(d): d for d in selected}
    return {'record_count': len(documents), 'unique_course_codes': len(set(codes)),
            'elective_designation_count': sum(d.metadata.get('record_kind') == 'elective_designation' for d in documents),
            'cross_page_records': sum(len(d.metadata['pdf_pages']) > 1 for d in documents),
            'requested_codes_not_found': sorted(set(requested_codes or []) - set(codes)),
            'records': [serialize_chunk(d) for d in unique.values()]}


def extract_catalogs(manifest, pdf_dir, basis, types=None, preview=False, sheet='catalog_sections', course_codes=None):
    rows, skipped = read_manifest(manifest, sheet, types)
    chunks, previews, boundary_warnings, course_warnings = [], [], [], []
    splitter = make_splitter()
    root = Path(pdf_dir).resolve()
    if not rows:
        raise ValueError('No complete matching manifest rows')
    with ExitStack() as stack:
        readers = {}
        for row in rows:
            path = (root / row['source_file']).resolve()
            if not path.is_relative_to(root) or path.suffix.lower() != '.pdf':
                raise ValueError(f'Invalid PDF source: {row["source_file"]}')
            if path not in readers:
                readers[path] = PdfReader(stack.enter_context(path.open('rb')))
            retained, warnings, end_found = select_section_pages(readers[path], row, basis, preview)
            boundary_warnings.extend(warnings)
            if row['document_type'] == 'course_descriptions':
                docs, issues, preamble = course_documents(retained)
                course_warnings.extend({**issue, 'catalog_year': row['catalog_year'],
                                        'manifest_row': row['manifest_row'],
                                        'source_file': row['source_file']} for issue in issues)
                if preview:
                    previews.append({'catalog_year': row['catalog_year'], 'source_file': row['source_file'],
                                     'document_type': row['document_type'], 'ignored_preamble_lines': preamble,
                                     **source_inventory_audit(retained, docs),
                                     **course_preview(docs, course_codes)})
                else:
                    chunks.extend(serialize_chunk(doc) for doc in docs)
                continue
            if preview:
                # Show the first and last retained pages, not excluded pages.
                endpoints = [retained[0]] if len(retained) == 1 else [retained[0], retained[-1]]
                for text, meta, removed in endpoints:
                    previews.append({**meta, 'start_marker': row['start_marker'],
                                     'end_marker': row['end_marker'],
                                     'end_marker_found': end_found if row['end_marker'] else None,
                                     'margin_lines_removed': removed,
                                     'text_preview': text[:1000], 'text_tail': text[-250:]})
                continue
            for text, meta, _ in retained:
                page_doc = Document(page_content=text, metadata=meta)
                for i, doc in enumerate(splitter.split_documents([page_doc])):
                    chunk = doc.page_content
                    metadata = {**doc.metadata, 'chunk_number': i + 1}
                    key = json.dumps([metadata, chunk], sort_keys=True, ensure_ascii=False)
                    chunks.append({'chunk_id': hashlib.sha256(key.encode()).hexdigest(),
                                   'text': chunk, 'metadata': metadata})
    return {'chunks': chunks, 'skipped_rows': skipped, 'previews': previews,
            'boundary_warnings': boundary_warnings, 'course_warnings': course_warnings,
            'page_basis': basis, 'selected_rows': len(rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, default=MANIFEST_PATH)
    parser.add_argument('--pdf-dir', type=Path, default=PDF_DIR)
    parser.add_argument('--sheet', default='catalog_sections')
    parser.add_argument('--page-basis', choices=['pdf', 'printed'], required=True)
    parser.add_argument('--document-type', action='append')
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--course-code', action='append', help='Preview a specific course code; repeat as needed.')
    parser.add_argument('--output', type=Path, default=CHUNKS_FILE)
    args = parser.parse_args()
    if args.course_code and not args.preview:
        parser.error('--course-code is a preview-only option')
    codes = []
    for code in args.course_code or []:
        match = re.fullmatch(rf'([A-Z]{{2,6}})\s*({COURSE_NUMBER})', code.strip().upper())
        if not match:
            parser.error(f'Invalid course code: {code}')
        codes.append(f'{match.group(1)} {match.group(2)}')
    result = extract_catalogs(args.manifest, args.pdf_dir, args.page_basis,
                              args.document_type, args.preview, args.sheet, codes)
    for row in result['skipped_rows']:
        print(f'SKIPPED {row}', file=sys.stderr)
    for warning in result['boundary_warnings']:
        print(f'BOUNDARY WARNING {warning}', file=sys.stderr)
    for warning in result['course_warnings']:
        print(f'COURSE WARNING {warning}', file=sys.stderr)
    if args.preview:
        print(json.dumps(result['previews'], indent=2, ensure_ascii=False))
        return
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temp = args.output.with_suffix('.tmp')
    temp.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
    temp.replace(args.output)
    print(f'Saved {len(result["chunks"])} chunks from {result["selected_rows"]} rows to {args.output}')


if __name__ == '__main__':
    main()
