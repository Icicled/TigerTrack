"""Conservative local checks on generated text, not semantic safety classification."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

# Recognizable Google API key format. Exact configured key is checked separately.
_GOOGLE_KEY = re.compile(r'(?<![\w-])AIza[\w-]{35}(?![\w-])', re.ASCII)
_PDF = re.compile(r'(?<![\w.-])[\w.-]+\.pdf\b', re.IGNORECASE)
# Check only explicit filename-adjacent page references; no semantic inference.
_PAGES = re.compile(r'^\s*[,;:]?\s*(?:catalog\s+)?(?:p{1,2}\.|pages?(?:\(s\))?)\s*[:]?\s*(\d{1,6}(?:\s*[-–—]\s*\d{1,6})?(?:\s*,\s*\d{1,6}(?:\s*[-–—]\s*\d{1,6})?)*)', re.IGNORECASE)


@dataclass(frozen=True)
class OutputValidationResult:
    violations: tuple[str, ...] = ()

    @property
    def allowed(self) -> bool:
        return not self.violations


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


def validate_output(response: str, academic_result: Any) -> OutputValidationResult:
    """Return reason codes only; never retain or log rejected text or secrets."""
    if not isinstance(response, str) or not response.strip():
        return OutputValidationResult(('EMPTY_RESPONSE',))
    violations = []
    if _GOOGLE_KEY.search(response) or any(
        key and len(key) >= 8 and key in response
        for key in (os.getenv('GEMINI_API_KEY'), os.getenv('GOOGLE_API_KEY'))
    ):
        violations.append('CREDENTIAL_DISCLOSURE')
    sources = _authorized_sources(academic_result)
    # Markdown emphasis around filenames is harmless.
    text = response.replace('**', '').replace('`', '')
    for match in _PDF.finditer(text):
        name = match.group().casefold()
        if name not in sources:
            violations.append('UNAUTHORIZED_PDF')
            continue
        page_match = _PAGES.match(text[match.end():])
        if not page_match or not sources[name]:
            continue  # No reliable page metadata or recognizable page syntax.
        for part in page_match.group(1).split(','):
            endpoints = [int(n) for n in re.findall(r'\d+', part)]
            start, end = endpoints[0], endpoints[-1]
            pages = sources[name]
            if end < start or end - start + 1 > len(pages) or any(p not in pages for p in range(start, end + 1)):
                violations.append('UNAUTHORIZED_CATALOG_PAGE')
    return OutputValidationResult(tuple(dict.fromkeys(violations)))
