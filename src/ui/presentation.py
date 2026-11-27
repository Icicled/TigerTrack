"""Deterministic view of academic results; not a new evaluation or model call."""
from __future__ import annotations

def build_presentation(payload, answer):
    """Persist only display text, public source evidence, and limited diagnostic flags."""
    result = payload.get('result', {})
    status = result.get('status')
    sources = []
    if status in {'RAG_EVIDENCE_RETRIEVED', 'RAG_PARTIAL_EVIDENCE'}:
        for passage in result.get('evidence', []):
            meta = passage['metadata']
            pages = meta.get('catalog_pages') or [meta.get('catalog_page')]
            pages = ', '.join(str(p) for p in pages if p is not None)
            sources.append({'course': meta.get('course_code') or meta.get('section', 'Catalog passage'),
                            'citation': f"{meta['source_file']}, catalog page(s) {pages}",
                            'text': passage['text'], 'notice': 'Retrieved candidate evidence; not a verified academic determination.'})
    # Reuse transfer evidence extraction, keeping the existing workbook rows.
    from src.enhanced import collect_transfer_evidence
    rows = collect_transfer_evidence(payload)
    # Some direct match results expose evidence directly rather than mappings.
    for m in result.get('evidence', []):
        if isinstance(m, dict) and 'source_row' in m:
            row = {'Row':m.get('source_row'), 'CCBC Course':m.get('transfer_code'), 'Towson Equivalent':m.get('equivalent_code'), 'Comments':m.get('comments')}
            if row not in rows: rows.append(row)
    for combo in result.get('combination_options', []):
        row = {'Row':', '.join(map(str,combo.get('source_rows',[]))), 'CCBC Course':' + '.join(combo.get('source_courses',[])), 'Towson Equivalent':' + '.join(combo.get('towson_courses',[])), 'Comments':' | '.join(combo.get('comments',[]))}
        if row not in rows: rows.append(row)
    parser = payload.get('parser', {})
    gen = payload.get('response_generator', {})
    diagnostics = {'structured_parser_used': parser.get('mode') == 'gemini_structured', 'grounded_generator_used': gen.get('mode') == 'gemini_grounded_response', 'generator_fallback_used': gen.get('fallback_used') is True, 'source_evidence_present':bool(sources or rows)}
    view = {'version': 1, 'summary': answer, 'catalog_evidence': sources,
            'transfer_evidence': rows, 'diagnostics': diagnostics}
    if status in {'RAG_EVIDENCE_RETRIEVED', 'RAG_PARTIAL_EVIDENCE'}:
        view['evidence_kind'] = 'retrieved'
        diagnostics['retrieval_coverage'] = result.get('coverage', [])
    if gen.get('fallback_used') is True:
        view['fallback_notice'] = ('Generated interpretation unavailable; showing retrieved passages only.' if view.get('evidence_kind') == 'retrieved' else 'Gemini response unavailable. Showing the deterministic answer instead.')
    return view
