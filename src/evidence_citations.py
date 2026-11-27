"""Request-local evidence references; academic interpretation remains with the LLM."""
from __future__ import annotations

import re
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from src.output_guard import OutputValidationResult, validate_output, _diagnostic_name
from src.input_guard import check_input

RAG_ANSWER_STATUSES = frozenset({'RAG_EVIDENCE_RETRIEVED', 'RAG_PARTIAL_EVIDENCE'})
# Only fields useful for academic interpretation; never forward local filenames,
# physical/printed page numbers, manifest offsets, chunk IDs or similarity scores.
_ACADEMIC_METADATA = ('catalog_year', 'document_type', 'program', 'section',
                      'course_code', 'course_title', 'units', 'description_present',
                      'record_kind', 'elective_level')
_RESULT_FIELDS = ('status', 'coverage', 'coverage_notes', 'catalog_years',
                  'requested_intents', 'notice', 'message')
_ID = r'S[1-9][0-9]{0,5}'
_REF = re.compile(r'\[(' + _ID + r'(?:[ \t]*[,;][ \t]*' + _ID + r')*)\]')
_SAFE_TOKEN = re.compile(r'[\[\]sS0-9,; \t-]{1,104}\Z')
_REF_LIKE = re.compile(r'\[(?=[ \t]*[sS](?:[ \t]*[0-9]|[ \t]*\]))[^\]\r\n]{0,200}\]?')
_PDF = re.compile(r'(?<![\w.-])[\w.-]+\.pdf\b', re.IGNORECASE)
# Restrict metadata used for rendering to ordinary basename tokens, not paths or markup.
_FILENAME = re.compile(r'[A-Za-z0-9_.-]{1,100}\.pdf\Z', re.IGNORECASE)

@dataclass(frozen=True)
class CitationSource:
    filename: str
    pages: tuple[int, ...]

    def render(self) -> str:
        label = 'p.' if len(self.pages) == 1 else 'pp.'
        return f'({self.filename}, {label} '+', '.join(map(str, self.pages))+')'


def prepare_catalog_evidence(result: dict[str, Any]):
    """Construct a fresh model view and a local ID-to-source map from the same order.

    No mutation of the original retrieval result, which remains authoritative for UI.
    Missing or invalid citation metadata fails closed rather than inventing a source.
    """
    view = {key: deepcopy(result[key]) for key in _RESULT_FIELDS if key in result}
    view['evidence'] = []
    sources: dict[str, CitationSource] = {}
    for i, passage in enumerate(result.get('evidence', []), 1):
        meta = passage['metadata']
        filename = meta.get('source_file')
        pages = meta.get('catalog_pages') or [meta.get('catalog_page')]
        if (not isinstance(filename, str) or not _FILENAME.fullmatch(filename)
                or not isinstance(pages, list) or not pages
                or any(type(p) is not int or p <= 0 or p > 999999 for p in pages)):
            raise ValueError('Invalid retrieved citation metadata')
        ref = f'S{i}'
        sources[ref] = CitationSource(filename, tuple(sorted(set(pages))))
        view['evidence'].append({'evidence_id': ref, 'text': passage['text'],
                                 'metadata': {key: deepcopy(meta[key]) for key in _ACADEMIC_METADATA if key in meta}})
    return view, sources


def _render_page_union(filename: str, pages: set[int]) -> str:
    """Format only explicitly authorized pages; never fill gaps in a range."""
    ordered = sorted(pages)
    runs = []
    for page in ordered:
        if runs and page == runs[-1][1] + 1:
            runs[-1][1] = page
        else:
            runs.append([page, page])
    label = 'p.' if len(ordered) == 1 else 'pp.'
    text = ', '.join(str(a) if a == b else f'{a}–{b}' for a, b in runs)
    return f'({filename}, {label} {text})'


def _consolidate_display_citations(answer: str, metadata: dict[int, tuple[CitationSource, ...]]) -> tuple[str, int, str]:
    """One source footer for repeated citations to a single verified document.

    Match only the canonical strings emitted by the resolver. The count check
    ensures we never remove extra occurrences outside the resolved markers.
    Preserve multi-document answers and code/link/HTML contexts verbatim.
    """
    if len(metadata) < 2:
        return answer, 0, "fewer_than_two_references"
    if any(len(group) != 1 for group in metadata.values()):
        return answer, 0, "multiple_documents"
    sources = [group[0] for group in metadata.values()]
    if len({source.filename for source in sources}) != 1:
        return answer, 0, "multiple_documents"
    if re.search(r'`|~~~|\\|<|\]\(|(?m:^ {4}\S|^\t\S)', answer):
        return answer, 0, "complex_markup"
    expected = Counter(source.render() for source in sources)
    pattern = re.compile('|'.join(re.escape(citation) for citation in expected))
    if Counter(pattern.findall(answer)) != expected:
        return answer, 0, "reference_count_mismatch"
    # Remove only citation spans and one preceding ordinary space. Do not
    # globally normalize whitespace, punctuation, or Markdown list structure.
    removal = re.compile(r' ?(?:' + pattern.pattern + r')')
    body = removal.sub('', answer).rstrip()
    if not body.strip():
        return answer, 0, "empty_body"
    pages = {page for source in sources for page in source.pages}
    return body + '\n\n' + _render_page_union(sources[0].filename, pages), len(sources) - 1, "consolidated"


def resolve_catalog_answer(response: str, result: dict[str, Any]):
    """Block credentials, monitor citation quality, and resolve safe current-request IDs.

    Unverified citation text remains visible for controlled evaluation. Diagnostic
    metadata excludes rejected prose and arbitrary malformed reference strings.
    """
    checked = validate_output(response, result)
    if 'CREDENTIAL_DISCLOSURE' in checked.violations or checked.citation_diagnostics.get('details_suppressed'):
        # Markdown-normalized credential matches must also fail, not merely hide diagnostics.
        return response, OutputValidationResult(tuple(dict.fromkeys((*checked.violations, 'CREDENTIAL_DISCLOSURE'))), {'details_suppressed': True})
    _, sources = prepare_catalog_evidence(result)
    groups = list(_REF.finditer(response))
    refs = [ref for m in groups for ref in re.findall(_ID,m.group(1))]
    unknown = list(dict.fromkeys(ref for ref in refs if ref not in sources))
    bad = [m for m in _REF_LIKE.finditer(response) if not _REF.fullmatch(m.group())]
    # Reject links, images and reference definitions regardless of grouping.
    bad_links = [m for m in groups if (m.start()>0 and response[m.start()-1] in ('!', '[', chr(92)))
                 or response[m.end():].startswith(']')
                 or response[m.end():].startswith('(')
                 or (not response[response.rfind('\n',0,m.start())+1:m.start()].strip()
                     and re.match(r'[ \t]*:', response[m.end():]))
                 or re.match(r'\[(?!S[1-9][0-9]{0,5}(?:\s*[,;]\s*S[1-9][0-9]{0,5})*\])', response[m.end():])]
    malformed = len(bad)+len(bad_links)
    malformed_details = [{'token': m.group() if _SAFE_TOKEN.fullmatch(m.group()) and check_input(m.group()).allowed else '[redacted malformed reference]',
                          'span': list(m.span()), 'length':len(m.group())} for m in (bad+bad_links)[:30]]
    violations = list(checked.violations)
    if _PDF.search(response.replace('**', '').replace('`', '')) and not violations:
        violations.append('RAW_PDF_REFERENCE')
    if not refs:
        violations.append('MISSING_EVIDENCE_REFERENCE')
    if unknown:
        violations.append('UNKNOWN_EVIDENCE_REFERENCE')
    if malformed:
        violations.append('MALFORMED_EVIDENCE_REFERENCE')
    diagnostics = {**checked.citation_diagnostics, 'citation_mode': 'request-local-evidence-id-v2',
                   'available_evidence_count': len(sources),
                   'cited_evidence_ids': list(dict.fromkeys(refs))[:100],
                   'unknown_evidence_ids': unknown[:100],
                   'malformed_reference_count': malformed,
                   'malformed_references': malformed_details,
                   'grouped_reference_count': sum(len(re.findall(_ID,m.group(1)))>1 for m in groups),
                   'reference_group_count': len(groups),
                   'resolved_sources': [], 'reference_count': len(refs)}
    # Do not resolve any marker overlapping malformed syntax or a Markdown
    # link/image. Keep the original text for evaluation instead of inventing
    # attribution. Valid independent groups can still be rendered.
    unsafe_spans = [m.span() for m in bad + bad_links]
    resolved_ids = []
    rendered_metadata: dict[int, tuple[CitationSource, ...]] = {}
    def render_group(match):
        ids = re.findall(_ID, match.group(1))
        if any(ref not in sources for ref in ids) or any(
            match.start() < end and match.end() > start for start, end in unsafe_spans
        ):
            return match.group()
        resolved_ids.extend(ids)
        # Consolidate identical metadata only within one citation group; retain
        # attribution across distinct claims and catalog years.
        selected = {}
        for ref in re.findall(_ID,match.group(1)):
            source=sources[ref]
            selected.setdefault(source.filename,set()).update(source.pages)
        group_sources = tuple(CitationSource(name,tuple(sorted(pages))) for name,pages in selected.items())
        citation = ' '.join(source.render() for source in group_sources)
        rendered_metadata[match.start()] = group_sources
        return citation
    answer = _REF.sub(render_group, response)
    final = validate_output(answer, result)
    if not final.allowed or final.citation_diagnostics.get('details_suppressed'):
        return response, OutputValidationResult(final.blocking_violations or ('CREDENTIAL_DISCLOSURE',), {'details_suppressed': True})
    diagnostics['resolved_sources'] = [{'evidence_id': ref, 'filename': _diagnostic_name(sources[ref].filename),
                                       'pages': list(sources[ref].pages)[:100]}
                                      for ref in dict.fromkeys(resolved_ids)][:100]
    # Preserve the established filename-match diagnostics for the rendered answer.
    diagnostics.update(final.citation_diagnostics)
    # Keep model-produced counts and pre-consolidation validation diagnostics.
    # Never mask citation-quality warnings or modify a rejected answer.
    diagnostics['display_citations_consolidated'] = 0
    diagnostics['display_citation_formatting'] = 'citation_warnings'
    if not violations and not final.violations:
        candidate, removed, status = _consolidate_display_citations(answer, rendered_metadata)
        diagnostics['display_citation_formatting'] = status
        if removed:
            candidate_check = validate_output(candidate, result)
            if not candidate_check.violations and not candidate_check.citation_diagnostics.get('details_suppressed'):
                answer = candidate
                diagnostics['display_citations_consolidated'] = removed
            else:
                diagnostics['display_citation_formatting'] = 'candidate_validation_failed'
    return answer, OutputValidationResult(tuple(dict.fromkeys((*violations, *final.violations))), diagnostics)


def monitor_non_catalog_references(response, result):
    checked = validate_output(response, result)
    if not checked.allowed or checked.citation_diagnostics.get('details_suppressed'):
        return checked
    refs = [ref for m in _REF.finditer(response) for ref in re.findall(_ID,m.group(1))]
    malformed = sum(not _REF.fullmatch(m.group()) for m in _REF_LIKE.finditer(response))
    violations = list(checked.violations)
    if refs: violations.append('UNKNOWN_EVIDENCE_REFERENCE')
    if malformed: violations.append('MALFORMED_EVIDENCE_REFERENCE')
    return OutputValidationResult(tuple(dict.fromkeys(violations)), {**checked.citation_diagnostics,
        'available_evidence_count':0,'reference_count':len(refs),'cited_evidence_ids':list(dict.fromkeys(refs))[:100],
        'unknown_evidence_ids':list(dict.fromkeys(refs))[:100],'malformed_reference_count':malformed})
