"""Conservative local checks on generated text, not semantic safety classification."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

# Recognizable Google API key format. Exact configured key is checked separately.
_GOOGLE_KEY = re.compile(r'(?<![\w-])AIza[\w-]{35}(?![\w-])', re.ASCII)
_PDF = re.compile(r'(?<![\w.-])[\w.-]+\.pdf\b', re.IGNORECASE)
# Check only explicit filename-adjacent page references; no semantic inference.
_PAGES = re.compile(r'^\s*[,;:]?\s*(?:catalog\s+)?(?:p{1,2}\.|pages?(?:\(s\))?)\s*[:]?\s*(\d{1,6}(?:\s*[-–—]\s*\d{1,6})?(?:\s*,\s*\d{1,6}(?:\s*[-–—]\s*\d{1,6})?)*)', re.IGNORECASE)


CITATION_WARNINGS = frozenset({
    'UNAUTHORIZED_PDF', 'UNAUTHORIZED_CATALOG_PAGE', 'RAW_PDF_REFERENCE',
    'MISSING_EVIDENCE_REFERENCE', 'UNKNOWN_EVIDENCE_REFERENCE',
    'MALFORMED_EVIDENCE_REFERENCE',
})


@dataclass(frozen=True)
class OutputValidationResult:
    violations: tuple[str, ...] = ()
    citation_diagnostics: dict[str, Any] = field(default_factory=dict)

    @property
    def blocking_violations(self) -> tuple[str, ...]:
        # Only known citation-quality issues are nonblocking. Unknown future
        # validation codes remain fail-closed until explicitly classified.
        return tuple(v for v in self.violations if v not in CITATION_WARNINGS)

    @property
    def warnings(self) -> tuple[str, ...]:
        return tuple(v for v in self.violations if v in CITATION_WARNINGS)

    @property
    def allowed(self) -> bool:
        return not self.blocking_violations


def _authorized_sources(result: Any) -> dict[str, set[int]]:
    sources: dict[str, set[int]] = {}
    def visit(value):
        if isinstance(value, dict):
            name = value.get('source_file')
            if isinstance(name, str) and name.lower().endswith('.pdf'):
                name = PurePosixPath(name.replace('\\', '/')).name.casefold()
                pages = sources.setdefault(name, set())
                raw = value.get('catalog_pages', [])
                if not raw and value.get('catalog_page') is not None:
                    raw = [value['catalog_page']]
                if isinstance(raw, list):
                    for page in raw:
                        if type(page) is int and page > 0:
                            pages.add(page)
                        elif isinstance(page, str) and re.fullmatch(r'\d{1,6}', page):
                            pages.add(int(page))
            for child in value.values():
                if isinstance(child, (dict, list)):
                    visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
    visit(result)
    return sources


# Only public catalog-shaped filenames are safe to retain in conversation diagnostics.
# Unknown free-form filenames may contain private names or other identifiers.
_PUBLIC_CATALOG = re.compile(
    r'(?:towson[-_.]?)?(?:20\d{2}[-_.](?:20)?\d{2})[-_.]?(?:undergrad(?:uate)?|catalog|undergrad(?:uate)?[-_.]catalog)\.pdf',
    re.IGNORECASE | re.ASCII,
)
_MAX_MATCHES = 40
_MAX_PAGES = 100


def _diagnostic_name(name: str) -> str:
    if (len(name) <= 100 and _PUBLIC_CATALOG.fullmatch(name)
            and not any(key and len(key) >= 8 and key.casefold() in name.casefold()
                        for key in (os.getenv('GEMINI_API_KEY'), os.getenv('GOOGLE_API_KEY')))):
        return name
    return '[redacted non-catalog filename]'


def validate_output(response: str, academic_result: Any) -> OutputValidationResult:
    """Return reason codes and bounded public citation metadata, never rejected prose or secrets."""
    if not isinstance(response, str) or not response.strip():
        return OutputValidationResult(('EMPTY_RESPONSE',))
    violations = []
    if _GOOGLE_KEY.search(response) or any(
        key and len(key) >= 8 and key in response
        for key in (os.getenv('GEMINI_API_KEY'), os.getenv('GOOGLE_API_KEY'))
    ):
        violations.append('CREDENTIAL_DISCLOSURE')
    sources = _authorized_sources(academic_result)
    diagnostics = {
        'authorized_source_count': len(sources),
        'authorized_sources': [
            {'filename': _diagnostic_name(name), 'pages': sorted(pages)[:_MAX_PAGES],
             'page_count': len(pages)}
            for name, pages in sorted(sources.items())[:_MAX_MATCHES]
        ],
        'matched_pdf_count': 0,
        'matches': [],
        'matching_rule': 'filename_casefold_exact_after_markdown_removal',
    }
    # Markdown emphasis around filenames is harmless.
    text = response.replace('**', '').replace('`', '')
    for match in _PDF.finditer(text):
        name = match.group().casefold()
        diagnostics['matched_pdf_count'] += 1
        page_match = _PAGES.match(text[match.end():])
        entry = {'matched_filename': _diagnostic_name(match.group()),
                 'normalized_filename': _diagnostic_name(name),
                 'filename_length': len(match.group()),
                 'filename_span': [match.start(), match.end()],
                 'filename_authorized': name in sources,
                 'page_reference_detected': bool(page_match),
                 'page_ranges': [], 'page_check': 'not_checked'}
        if len(diagnostics['matches']) < _MAX_MATCHES:
            diagnostics['matches'].append(entry)
        if name not in sources:
            violations.append('UNAUTHORIZED_PDF')
            entry['page_check'] = 'filename_rejected'
            continue
        if not page_match or not sources[name]:
            entry['page_check'] = 'no_page_reference' if not page_match else 'no_authorized_page_metadata'
            continue  # No reliable page metadata or recognizable page syntax.
        entry['page_check'] = 'passed'
        for part in page_match.group(1).split(','):
            endpoints = [int(n) for n in re.findall(r'\d+', part)]
            start, end = endpoints[0], endpoints[-1]
            if len(entry['page_ranges']) < _MAX_PAGES:
                entry['page_ranges'].append([start, end])
            pages = sources[name]
            if end < start or end - start + 1 > len(pages) or any(p not in pages for p in range(start, end + 1)):
                violations.append('UNAUTHORIZED_CATALOG_PAGE')
                entry['page_check'] = 'rejected'
    diagnostics['matches_truncated'] = diagnostics['matched_pdf_count'] > _MAX_MATCHES
    # Also suppress diagnostics if Markdown removal reconstructs a credential.
    normalized_credential = _GOOGLE_KEY.search(text) or any(
        key and len(key) >= 8 and key in text
        for key in (os.getenv('GEMINI_API_KEY'), os.getenv('GOOGLE_API_KEY'))
    )
    if 'CREDENTIAL_DISCLOSURE' in violations or normalized_credential:
        # A key reconstructed after Markdown normalization is also blocking.
        return OutputValidationResult(('CREDENTIAL_DISCLOSURE',), {'details_suppressed': True})
    elif 'UNAUTHORIZED_PDF' in violations and os.getenv('TIGERTRACK_DEBUG_CITATION_TOKENS') == '1':
        # Explicit local synthetic-test opt-in; never persist these raw tokens.
        # Restrict output to the exact matched filename, not surrounding prose.
        from src.input_guard import check_input
        from itertools import islice
        for match in islice(_PDF.finditer(text), _MAX_MATCHES):
            token = match.group()
            if token.casefold() not in sources:
                if re.fullmatch(r'[A-Za-z0-9_.-]{1,100}', token) and check_input(token).allowed:
                    print(f'[TigerTrack citation debug] unmatched filename: {token!r}')
                else:
                    print('[TigerTrack citation debug] unmatched filename suppressed')
    return OutputValidationResult(tuple(dict.fromkeys(violations)), diagnostics)
