"""Offline, exact catalog course lookup; no embeddings or eligibility decisions."""
import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import re
import unicodedata

from .config import CHUNKS_FILE

# The current corpus contains course descriptions for this year only.
DEFAULT_COURSE_YEAR = '2026-2027'
CODE = re.compile(r'([A-Z]{2,6})\s*(\d{3}[A-Z]?|[A-Z]\d{2}|LLE|ULE)')
YEAR = re.compile(r'\d{4}-\d{4}')
# Only explicit catalog labels. Do not infer prerequisite logic from prose.
LABEL = re.compile(
    r'(?<![\w-])(?P<label>pre[- ]?requisites?|co[- ]?requisites?|'
    r'core\s+curriculum|core|lab/class\s+fee|lab\s+fee|class\s+fee|'
    r'fees?|grading|restrictions?|repeatability)\s*:', re.IGNORECASE)
PREREQ = re.compile(r'pre[- ]?requisites?', re.IGNORECASE)
COREQ = re.compile(r'co[- ]?requisites?', re.IGNORECASE)


def normalize_code(value):
    if not isinstance(value, str):
        raise ValueError('Course code must be a string')
    match = CODE.fullmatch(unicodedata.normalize('NFKC', value).strip().upper())
    if not match:
        raise ValueError(f'Invalid course code: {value!r}; expected a code such as COSC 237')
    return f'{match[1]} {match[2]}'


def normalize_year(value):
    if not isinstance(value, str):
        raise ValueError('Catalog year must be a string')
    value = value.strip().replace('–', '-').replace('—', '-')
    if not YEAR.fullmatch(value) or int(value[5:]) != int(value[:4]) + 1:
        raise ValueError('Expected consecutive four-digit catalog years, e.g. 2026-2027')
    return value


def requirement_evidence(record):
    """Return explicitly labeled excerpts, plus a conservative status.

    Excerpts continue to the next recognized label or end of record. They may
    contain additional prose. The complete unchanged source is also returned
    by lookup; no inference about unlabeled conditions or AND/OR precedence.
    """
    meta = record['metadata']
    # Normalize whitespace and PDF ligatures only in evidence, not source.
    text = ' '.join(unicodedata.normalize('NFKC', record['text']).split())
    labels = list(LABEL.finditer(text))
    prereqs, coreqs = [], []
    for i, label in enumerate(labels):
        end = labels[i + 1].start() if i + 1 < len(labels) else len(text)
        clause = text[label.end():end].strip()
        if not clause:
            continue
        item = {'label': label['label'], 'text': clause}
        if PREREQ.fullmatch(label['label']):
            prereqs.append(item)
        elif COREQ.fullmatch(label['label']):
            coreqs.append(item)
    if meta.get('record_kind') == 'elective_designation':
        status = 'ELECTIVE_DESIGNATION'
    elif meta.get('description_present') is False:
        status = 'DESCRIPTION_UNAVAILABLE'
    elif prereqs or coreqs:
        status = 'LABELED_EVIDENCE_FOUND'
    else:
        status = 'NO_EXPLICIT_LABEL_FOUND'
    return {'status': status, 'prerequisites': prereqs, 'corequisites': coreqs,
            'notice': 'Labeled excerpts are not a complete registration rule or eligibility decision. '
                      'Review the full course text for unlabeled restrictions and other requirements. '
                      'A missing label does not establish that no prerequisites exist.'}


class CourseLookup:
    """Load once, then perform exact lookups indexed by year and course code."""
    def __init__(self, chunks_path=CHUNKS_FILE):
        self.path = Path(chunks_path)
        data = json.loads(self.path.read_text(encoding='utf-8'))
        self.records = {}
        self.years = set()
        ids = set()
        for record in data['chunks']:
            meta = record['metadata']
            if meta.get('document_type') != 'course_descriptions':
                continue
            year = normalize_year(meta['catalog_year'])
            code = normalize_code(meta['course_code'])
            key = (year, code)
            if key in self.records:
                raise ValueError(f'Duplicate course record: {year} / {code}')
            chunk_id = record['chunk_id']
            if not chunk_id or chunk_id in ids or not record['text'].strip():
                raise ValueError(f'Invalid or duplicate course chunk: {year} / {code}')
            ids.add(chunk_id)
            self.records[key] = record
            self.years.add(year)
        if not self.records:
            raise ValueError('No course descriptions found in chunks file')

    def lookup(self, course_code, *, catalog_year=DEFAULT_COURSE_YEAR):
        code, year = normalize_code(course_code), normalize_year(catalog_year)
        record = self.records.get((year, code))
        base = {'course_code': code, 'catalog_year': year,
                'available_course_catalog_years': sorted(self.years),
                'retrieval_method': 'exact_metadata', 'record': None,
                'requirement_evidence': None}
        if year not in self.years:
            return {**base, 'status': 'NO_CATALOG_COVERAGE'}
        if record is None:
            return {**base, 'status': 'COURSE_NOT_FOUND'}
        return {**base, 'status': 'COURSE_FOUND', 'record': deepcopy(record),
                'requirement_evidence': requirement_evidence(record)}

    def audit(self):
        counts = Counter(requirement_evidence(r)['status'] for r in self.records.values())
        return {'total_course_records': len(self.records),
                'unique_year_code_pairs': len(self.records),
                'records_by_year': dict(sorted(Counter(y for y, _ in self.records).items())),
                'requirement_evidence_status_counts': dict(sorted(counts.items())),
                'notice': 'Structural coverage and explicit-label counts, not extraction accuracy.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('course_codes', nargs='*')
    parser.add_argument('--catalog-year', default=DEFAULT_COURSE_YEAR)
    parser.add_argument('--chunks', type=Path, default=CHUNKS_FILE)
    parser.add_argument('--audit', action='store_true')
    args = parser.parse_args()
    if not args.course_codes and not args.audit:
        parser.error('Provide course codes or --audit')
    service = CourseLookup(args.chunks)
    result = {}
    if args.audit:
        result['audit'] = service.audit()
    if args.course_codes:
        result['results'] = [service.lookup(code, catalog_year=args.catalog_year)
                             for code in args.course_codes]
    # ensure_ascii makes output safe on Windows consoles with legacy encodings.
    print(json.dumps(result, indent=2, ensure_ascii=True))


if __name__ == '__main__':
    main()
