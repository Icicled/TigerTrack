"""Optional stateful entry point; stateless evaluation entry points unchanged."""
from .context import AcademicContext, TaskAnchor, normalize_context, explicit_codes, COURSE_FIELDS
from .database import ConversationStore
from src.input_guard import check_input
from src.semantic_safety import HISTORY_EXCLUDED_STATUSES, safety_payload
from src.academic_pipeline import ask_enhanced, build_user_summary
from src.enhanced import ask_fully_enhanced
from src.request_parser import DEFAULT_PARSER_MODEL
from src.response_generator import DEFAULT_RESPONSE_MODEL


def run_conversation_turn(store: ConversationStore, conversation_id: str, question: str,
                          parser_model=DEFAULT_PARSER_MODEL,response_model=DEFAULT_RESPONSE_MODEL, *, on_safety_clear=None):
    decision=check_input(question)
    if not decision.allowed:
        payload=safety_payload(decision.status,'local_guard')
        return dict(payload=payload,answer=decision.message,saved=False)
    snapshot=store.get(conversation_id)
    context=normalize_context(snapshot['context'])
    # First turn and reset: original stateless path, no added context tokens.
    options={'context':context} if (context.last_intent is not None or context.previous_task is not None or context.pending_task is not None) else {}
    if on_safety_clear is not None:
        options['on_safety_clear'] = on_safety_clear
    if not snapshot['messages'] and snapshot['title']=='New conversation':
        options['generate_title']=True
    if store.mode=='fully_enhanced':
        # Scope refusals remain visible locally but are not reused as model context.
        recent = [m for m in snapshot['messages'] if not m.get('local_transcript_only')][-4:]
        payload=ask_fully_enhanced(question,parser_model=parser_model,response_model=response_model,
                                  **({"recent_messages": recent} if recent else {}),
                                  **options)
        answer=payload['final_answer']
    else:
        payload=ask_enhanced(question,parser_model=parser_model,**options)
        answer=build_user_summary(payload)
    route=payload.get('route',{}); result=payload.get('result',{})
    if route.get('safety_status')!='CLEAR' or not isinstance(result,dict) or result.get('status') in HISTORY_EXCLUDED_STATUSES | {'ERROR', None}:
        return dict(payload=payload,answer=answer,saved=False)
    parser=payload.get('parser',{})
    # Diagnostics describe the actual loaded snapshot, not the visible transcript.
    # They are local only; model inputs are assembled before this metadata exists.
    memory={"enabled":True,"context_loaded":True,
            "previous_context":context.model_dump()}
    payload['memory_diagnostics']=memory
    # Safe acknowledgments and scope refusals retain the academic snapshot.
    if result.get('status') in {'ACADEMIC_CONVERSATION', 'OUT_OF_SCOPE'}:
        action = 'preserved_scope_refusal' if result['status'] == 'OUT_OF_SCOPE' else 'preserved_conversation'
        memory.update(context_action=action, context_saved=True, next_context=context.model_dump())
        store.append_turn(conversation_id,snapshot['revision'],question,answer,context,payload=payload)
        return dict(payload=payload,answer=answer,saved=True)
    # Advising referrals are retained but clear inherited academic facts.
    if result.get('status') == 'ADVISOR_REQUIRED':
        next_context=AcademicContext()
        memory.update(context_action='cleared_advising',context_saved=True,
                      next_context=next_context.model_dump())
        store.append_turn(conversation_id,snapshot['revision'],question,answer,next_context,payload=payload)
        return dict(payload=payload,answer=answer,saved=True)

    next_context=AcademicContext()
    action='cleared_unresolved'
    unresolved=(route.get('needs_clarification') or result.get('status') in
                {'INSUFFICIENT_INFORMATION','NOT_IMPLEMENTED',None})
    # Some retrieval paths request missing information without setting the parser flag.
    # Preserve a resolved task on a pure evidence/transport failure, not an incomplete one.
    if result.get('status')=='RAG_NO_EVIDENCE' and result.get('coverage_notes'):
        unresolved=True
    try:
        # A partial parse may retain task anchors, but never treat unclear
        # coursework corrections as established facts. Reject invalid roles.
        candidate=AcademicContext.from_route({**route,'needs_clarification':False})
        current_codes=explicit_codes(question)
        valid_roles=all(set(getattr(candidate,k)) <= current_codes | set(getattr(context,k)) | set().union(*(set(getattr(a,k,[])) for a in (context.previous_task,context.pending_task) if a)) for k in COURSE_FIELDS)
        if parser.get('context_validation_passed') is False or not valid_roles:
            action='cleared_invalid_context'
        elif not unresolved:
            next_context=candidate
            action='replaced_resolved'
        else:
            next_context=_clarification_anchors(context,candidate)
            if next_context.last_intent is not None:
                action='retained_task_anchors_only'
            else:
                # Keep the unresolved task distinct from the last resolved topic.
                # Neither anchor can carry coursework or an academic conclusion.
                anchor = (TaskAnchor(**{k:getattr(context,k) for k in TaskAnchor.model_fields})
                          if context.last_intent else context.previous_task)
                pending = TaskAnchor(**{k:getattr(candidate,k) for k in TaskAnchor.model_fields})
                next_context=AcademicContext(previous_task=anchor,pending_task=pending)
                action='suspended_task_anchors'
    except (ValueError,KeyError,TypeError):
        action='cleared_invalid_context'
    memory.update(context_action=action,context_saved=True,next_context=next_context.model_dump())
    store.append_turn(conversation_id,snapshot['revision'],question,answer,next_context,payload=payload)
    return dict(payload=payload,answer=answer,saved=True)


def _clarification_anchors(previous, candidate):
    """Keep only compatible task references; never keep uncertain coursework.

    This does not classify the question or repair the parser's decision. A
    different task, conflicting target, or ambiguous prior target is handled
    separately as a pending task and a suspended task anchor.
    A retained target is a conversational reference, not an eligibility finding.
    """
    def family(intent):
        if intent in {'PREREQUISITE_LOOKUP','PREREQUISITE_ELIGIBILITY'}:
            return 'prerequisite'
        if intent in {'TRANSFER_EQUIVALENCY','TRANSFER_REQUIREMENT_MATCH'}:
            return 'transfer'
        return intent
    task=family(candidate.last_intent)
    if not task or task != family(previous.last_intent):
        return AcademicContext()
    if task=='prerequisite':
        if not previous.target_courses or (candidate.target_courses and candidate.target_courses!=previous.target_courses) or (len(previous.target_courses)>1 and not candidate.target_courses):
            return AcademicContext()
        if candidate.course_catalog_year != previous.course_catalog_year:
            return AcademicContext()
        return AcademicContext(last_intent=candidate.last_intent,
                               target_courses=previous.target_courses,
                               course_catalog_year=previous.course_catalog_year)
    if task=='DEGREE_REQUIREMENT_STATUS':
        # Retain only fields the parser reaffirmed, never omitted or conflicting
        # years/tracks. This is not an assertion of completed degree credit.
        year=candidate.catalog_year if candidate.catalog_year==previous.catalog_year else None
        track=candidate.track if candidate.track==previous.track else None
        if year or track:
            return AcademicContext(last_intent=candidate.last_intent,catalog_year=year,track=track,
                                   retrieval_scopes=candidate.retrieval_scopes if candidate.retrieval_scopes==previous.retrieval_scopes else [])
    if task=='POLICY_INFORMATION' and previous.policy_topic and candidate.policy_topic==previous.policy_topic:
        return AcademicContext(last_intent='POLICY_INFORMATION',policy_topic=previous.policy_topic)
    if task=='transfer' and candidate.transfer_institution==previous.transfer_institution=='CCBC':
        # A missing or changed source/target is not proof of continuity.
        if (candidate.source_courses==previous.source_courses and
                candidate.target_courses==previous.target_courses and
                (candidate.source_courses or candidate.target_courses)):
            return AcademicContext(last_intent=candidate.last_intent,transfer_institution='CCBC',
                                   source_courses=candidate.source_courses,target_courses=candidate.target_courses)
    return AcademicContext()
