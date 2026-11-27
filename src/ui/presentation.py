"""Deterministic view of academic results; not a new evaluation or model call."""
from __future__ import annotations
import re
from src.memory.context import POLICY_TOPICS

# Diagnostic fields are deliberately bounded; never show raw model output,
# exception messages, prompts, named mentions, or arbitrary missing-info text.
_INTENTS={'PREREQUISITE_LOOKUP','PREREQUISITE_ELIGIBILITY','DEGREE_REQUIREMENT_STATUS',
          'TRANSFER_EQUIVALENCY','TRANSFER_REQUIREMENT_MATCH','POLICY_INFORMATION',
          'ADVISOR_REQUIRED','OUT_OF_SCOPE','ACADEMIC_CONVERSATION'}
_CODE=re.compile(r'[A-Z]{2,6} \d{3}[A-Z]?\Z')
_YEARS={f'{i}-{i+1}' for i in range(2017,2027)}
_TRACKS={'Business','Systems','Interface Design','Data Analytics','Data Analytics and AI'}
_VIOLATIONS={'EMPTY_RESPONSE','CREDENTIAL_DISCLOSURE','UNAUTHORIZED_PDF','UNAUTHORIZED_CATALOG_PAGE',
             'RAW_PDF_REFERENCE','MISSING_EVIDENCE_REFERENCE','UNKNOWN_EVIDENCE_REFERENCE','MALFORMED_EVIDENCE_REFERENCE'}
_ERROR_TYPES={'OutputValidationRejected','ValueError','TypeError','AttributeError','RuntimeError',
              'TimeoutError','ReadTimeout','ConnectTimeout','ConnectError','ConnectionError',
              'APIError','ClientError','ServerError','ValidationError','EmptyResponse'}
_ACTIONS={'cleared_advising','cleared_unresolved','cleared_invalid_context',
          'replaced_resolved','retained_task_anchors_only','suspended_task_anchors','preserved_conversation','preserved_scope_refusal'}


def _enum(value, allowed):
    return value if isinstance(value,str) and value in allowed else None


def _codes(values):
    return [v for v in values[:100] if isinstance(v,str) and _CODE.fullmatch(v)] if isinstance(values,list) else []


def _academic_fields(data):
    if not isinstance(data,dict): data={}
    return {**{k:_codes(data.get(k)) for k in ('target_courses','source_courses','completed_courses','in_progress_courses','transfer_courses')},
            'catalog_year':_enum(data.get('catalog_year'),_YEARS),
            'course_catalog_year':_enum(data.get('course_catalog_year'),_YEARS),
            'track':_enum(data.get('track'),_TRACKS),
            'transfer_institution':_enum(data.get('transfer_institution'),{'CCBC'}),
            'retrieval_scopes':[v for v in (data.get('retrieval_scopes') or []) if _enum(v,{'is_major_requirements','core_requirements','general_degree_requirements'})] if isinstance(data.get('retrieval_scopes'),list) else [],
            'policy_topic':_enum(data.get('policy_topic'),POLICY_TOPICS)}


def _context_fields(data):
    if not isinstance(data,dict): return None
    return {'last_intent':_enum(data.get('last_intent'),_INTENTS),**_academic_fields(data),
            **{k:({'last_intent':_enum(data[k].get('last_intent'),_INTENTS), **_academic_fields(data[k])} if isinstance(data.get(k),dict) else None) for k in ('previous_task','pending_task')}}


def _turn_diagnostics(payload):
    parser=payload.get('parser',{})
    route=payload.get('route',{})
    gen=payload.get('response_generator',{})
    memory=payload.get('memory_diagnostics',{})
    # Never expose extracted fields for rejected requests.
    if route.get('safety_status')!='CLEAR': return {}
    result=payload.get('result',{})
    status=result.get('status')
    fields=_academic_fields(route)
    previous=_context_fields(memory.get('previous_context'))
    out={'parser_prompt_version':_enum(parser.get('prompt_version'),{'contextual-v2','contextual-v3','contextual-v4'}),
         'title_prompt_version':_enum(parser.get('title_prompt_version'),{'conversation-title-v1'}),
         'response_prompt_version':_enum(gen.get('prompt_version'),{'student-friendly-v8-evidence-ids','student-friendly-v9-refinement','student-friendly-v10-evaluation','student-friendly-v11-final'}),
         'parsed_intent':_enum(parser.get('parsed_intent'),_INTENTS),
         'routed_intent':_enum(route.get('intent'),_INTENTS),
         'additional_academic_intents':[i for i in route.get('additional_academic_intents',[]) if _enum(i,_INTENTS)],
         'handler':_enum(route.get('handler'),{'catalog_rag','transfer','prerequisite','degree_status','policy','advisor_redirect','out_of_scope','academic_conversation'}),
         'parsed_target_courses':fields.pop('target_courses'),
         'parsed_completed_courses':fields.pop('completed_courses'),
         'parsed_concurrent_courses':_codes(route.get('concurrent_courses')),
         'parsed_other_academic_fields':fields,
         'schema_validation_passed':parser.get('mode')=='gemini_structured',
         'parsed_needs_clarification':parser.get('parsed_needs_clarification') if type(parser.get('parsed_needs_clarification')) is bool else None,
         'parser_needs_clarification':route.get('needs_clarification') is True,
         'result_status':status if isinstance(status,str) and re.fullmatch(r'[A-Z_]{1,64}',status) else None,
         'memory_enabled':memory.get('enabled') is True,
         'context_loaded':memory.get('context_loaded') is True,
         'active_context_present':bool(previous and previous['last_intent']),
         'context_forwarded_to_parser':parser.get('context_forwarded_to_parser') is True,
         'context_validation_passed':parser.get('context_validation_passed') if type(parser.get('context_validation_passed')) is bool else None,
         'context_saved':memory.get('context_saved') is True,
         'context_action':_enum(memory.get('context_action'),_ACTIONS),
         'generator_attempted':gen.get('mode') in {'gemini_grounded_response','retrieval_only_fallback','deterministic_fallback'}}
    if memory.get('enabled') is True:
        out['previous_academic_context']=previous
        out['next_academic_context']=_context_fields(memory.get('next_context'))
    if gen.get('fallback_used') is True:
        out['generator_error_type']=_enum(gen.get('error_type'),_ERROR_TYPES) or 'OtherError'
        code=gen.get('http_status')
        if type(code) is int and 400<=code<=599: out['generator_http_status']=code
        out['output_validation']=[v for v in gen.get('output_validation',[]) if _enum(v,_VIOLATIONS)]
    if 'citation_warnings' in gen:
        out['citation_warnings']=[v for v in gen.get('citation_warnings',[]) if _enum(v,_VIOLATIONS)]
    if isinstance(gen.get('citation_diagnostics'),dict):
        out['citation_validation_details']=gen['citation_diagnostics']
    return out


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
    from src.academic_pipeline import collect_transfer_evidence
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
    diagnostics.update(_turn_diagnostics(payload))
    view = {'version': 1, 'summary': answer, 'catalog_evidence': sources,
            'transfer_evidence': rows, 'diagnostics': diagnostics}
    if status in {'RAG_EVIDENCE_RETRIEVED', 'RAG_PARTIAL_EVIDENCE'}:
        view['evidence_kind'] = 'retrieved'
    if result.get('comment_candidates'):
        view['evidence_kind'] = 'transfer_candidate'
    if 'coverage' in result:
        diagnostics['retrieval_coverage'] = result.get('coverage', [])
    if diagnostics.get('citation_warnings'):
        view['citation_warning_notice'] = ('Citation quality warning: some generated references could not be verified. Review the retrieved evidence where available.')
    if gen.get('fallback_used') is True:
        if gen.get('error_type') == 'OutputValidationRejected':
            view['fallback_notice'] = ('Generated interpretation rejected by output validation; showing retrieved passages only.' if view.get('evidence_kind') == 'retrieved' else 'Generated response rejected by output validation. Showing the local fallback instead.')
        else:
            view['fallback_notice'] = ('Generated interpretation unavailable; showing retrieved passages only.' if view.get('evidence_kind') == 'retrieved' else 'Gemini response unavailable. Showing the deterministic answer instead.')
    return view
