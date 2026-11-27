"""Retrieve catalog passages, not calculated academic answers."""
from __future__ import annotations

from pathlib import Path
from functools import partial

from .config import INDEX_FILE

ACADEMIC_INTENTS = frozenset({'PREREQUISITE_LOOKUP', 'PREREQUISITE_ELIGIBILITY',
                              'DEGREE_REQUIREMENT_STATUS', 'POLICY_INFORMATION'})
RAG_STATUSES = frozenset({'RAG_EVIDENCE_RETRIEVED', 'RAG_PARTIAL_EVIDENCE',
                          'RAG_NO_EVIDENCE', 'RAG_UNAVAILABLE'})
LATEST = '2026-2027'


def dispatch_catalog(request, question, *, retriever=None, index_path=None):
    """Use the finished index only. Select years by evidence purpose; never silently substitute another year."""
    index_path = INDEX_FILE if index_path is None else Path(index_path)
    base = {'evidence': [], 'coverage': [], 'retrieval_method': 'vector_cosine'}
    if retriever is None:
        if not index_path.is_file():
            return {**base, 'status': 'RAG_UNAVAILABLE', 'message':
                    'The catalog search index is not ready yet. I cannot verify this academic question from catalog evidence right now.'}
        try:
            from .retriever import retrieve
            from .embeddings import embed
        except ImportError:
            return {**base, 'status': 'RAG_UNAVAILABLE', 'message':
                    'Catalog retrieval is temporarily unavailable. I cannot verify the answer right now.'}
        # Reuse a successful query embedding across category and course filters.
        # This cache exists only for this request and never touches the index.
        query_cache = {}

        def cached_embed(texts, *, task, model, dimensions):
            key = (tuple(texts), task, model, dimensions)
            if key not in query_cache:
                query_cache[key] = embed(texts, task=task, model=model, dimensions=dimensions)
            return query_cache[key]

        retriever = partial(retrieve, embedder=cached_embed)
    intents = list(dict.fromkeys([request.intent, *getattr(request, 'additional_academic_intents', [])]))
    degree_years = list(dict.fromkeys(y for y in (request.catalog_year or LATEST,
                                                request.comparison_catalog_year) if y))
    plans = []
    missing = []
    if 'DEGREE_REQUIREMENT_STATUS' in intents:
        if request.student_specific and (not request.catalog_year or not request.track):
            missing.append('Please specify your applicable degree catalog year and Information Systems track before I compare your coursework.')
        else:
            for year in degree_years:
                for kind, k in [('is_major_requirements', 16), ('core_requirements', 6), ('general_degree_requirements', 6)]:
                    plans.append((year, kind, None, k, 'degree', kind == 'is_major_requirements'))
    if any(i.startswith('PREREQUISITE') for i in intents):
        course_year = getattr(request, 'course_catalog_year', None) or LATEST
        if course_year != LATEST:
            missing.append(f'Historical course descriptions for {course_year} are outside the indexed scope. Current course information is indexed for {LATEST}; it cannot establish historical prerequisites.')
        elif not request.target_courses:
            missing.append('Please specify the course code whose description or prerequisites you want to check.')
        else:
            for code in request.target_courses:
                plans.append((LATEST, 'course_descriptions', code, 4, 'course', True))
    if 'POLICY_INFORMATION' in intents:
        for kind, k in [('academic_policy', 8), ('transfer_policy', 4), ('general_degree_requirements', 4), ('core_requirements', 4)]:
            plans.append((LATEST, kind, None, k, 'policy', kind == 'academic_policy'))
    base['requested_intents'] = intents
    base['coverage_notes'] = missing
    base['catalog_years'] = list(dict.fromkeys(p[0] for p in plans))
    seen = set(); failed = False; missing_required = bool(missing)
    for year, kind, code, k, purpose, required in plans:
        # Distinguish historical degree evidence from current registration evidence.
        # Preserve one embedding per year by reusing the same query across filters.
        query = ' | '.join(filter(None, [year, ', '.join(intents), request.track, ', '.join(request.target_courses), question]))
        scope = {'catalog_year': year, 'document_type': kind}
        if code:
            scope['course_code'] = code
        if kind == 'is_major_requirements':
            scope['program'] = 'Information Systems'
        eligible_count = None
        try:
            found = retriever(query, **scope, k=k, index_path=index_path)
            matches = [m for m in found.get('matches', []) if isinstance(m.get('text'), str)
                       and m['text'].strip() and all(m.get('metadata', {}).get(key) == value
                                                    for key, value in scope.items())]
            eligible_count = found.get('eligible_count')
            state = 'EVIDENCE_RETRIEVED' if matches else 'NO_INDEXED_COVERAGE'
        except Exception:
            matches = []; state = 'RETRIEVAL_FAILED'; failed = True
        base['coverage'].append({**scope, 'purpose': purpose, 'status': state, 'count': len(matches),
                                 'eligible_count': eligible_count,
                                 'truncated': type(eligible_count) is int and eligible_count > len(matches)})
        if not matches and required:
            missing_required = True
            if purpose == 'course':
                missing.append(f'I could not retrieve a usable current course description for {code} ({year}). This does not establish that the course was discontinued or that it has no prerequisites.')
            else:
                missing.append(f'No usable {kind.replace("_", " ")} evidence was retrieved for {year}.')
        for match in matches:
            cid = match['chunk_id']
            if cid not in seen:
                seen.add(cid); base['evidence'].append(match)
    if not base['evidence']:
        return {**base, 'status': 'RAG_UNAVAILABLE' if failed else 'RAG_NO_EVIDENCE', 'message':
                'Catalog retrieval was unavailable. I cannot verify the answer right now.' if failed else
                (' '.join(missing) if missing else
                 'I could not retrieve supporting catalog evidence for the requested course, topic or year. I cannot verify the answer from the available index.')}
    return {**base, 'status': 'RAG_PARTIAL_EVIDENCE' if failed or missing_required else 'RAG_EVIDENCE_RETRIEVED',
            'notice': 'Retrieved passages are candidate evidence, not verified academic conclusions or a complete catalog section.'}
