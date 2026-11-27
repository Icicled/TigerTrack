"""Optional stateful entry point; stateless evaluation entry points unchanged."""
from .context import AcademicContext, normalize_context, explicit_codes, COURSE_FIELDS
from .database import ConversationStore
from src.input_guard import check_input
from src.semantic_safety import HISTORY_EXCLUDED_STATUSES, safety_payload
from src.enhanced import ask_enhanced, build_user_summary
from src.enhanced_llm import ask_fully_enhanced
from src.request_parser import DEFAULT_PARSER_MODEL
from src.response_generator import DEFAULT_RESPONSE_MODEL


def run_conversation_turn(store: ConversationStore, conversation_id: str, question: str,
                          parser_model=DEFAULT_PARSER_MODEL,response_model=DEFAULT_RESPONSE_MODEL):
    decision=check_input(question)
    if not decision.allowed:
        payload=safety_payload(decision.status,'local_guard')
        return dict(payload=payload,answer=decision.message,saved=False)
    snapshot=store.get(conversation_id)
    context=normalize_context(snapshot['context'])
    # First turn and reset: original stateless path, no added context tokens.
    options={'context':context} if context.last_intent is not None else {}
    if store.mode=='fully_enhanced':
        payload=ask_fully_enhanced(question,parser_model=parser_model,response_model=response_model,
                                  **({"recent_messages": snapshot["messages"][-4:]} if snapshot["messages"] else {}),
                                  **options)
        answer=payload['final_answer']
    else:
        payload=ask_enhanced(question,parser_model=parser_model,**options)
        answer=build_user_summary(payload)
    route=payload.get('route',{}); result=payload.get('result',{})
    if route.get('safety_status')!='CLEAR' or not isinstance(result,dict) or result.get('status') in HISTORY_EXCLUDED_STATUSES | {'ERROR', None}:
        return dict(payload=payload,answer=answer,saved=False)
    # Advising referrals are valid chat turns, but not verified academic facts.
    # Clear the active snapshot so a later ambiguous follow-up cannot inherit
    # an unrelated course from before the advising question.
    if result.get('status') == 'ADVISOR_REQUIRED':
        store.append_turn(conversation_id,snapshot['revision'],question,answer,AcademicContext(),payload=payload)
        return dict(payload=payload,answer=answer,saved=True)
    # Replace, don't blindly union old and new records. An unresolved turn resets
    # the snapshot, so an ambiguous correction cannot leave a stale course claim.
    next_context=AcademicContext()
    if not route.get('needs_clarification') and result.get('status') not in {'INSUFFICIENT_INFORMATION','NOT_IMPLEMENTED',None}:
        try:
            candidate=AcademicContext.from_route(route)
            current_codes=explicit_codes(question)
            if all(set(getattr(candidate,k)) <= current_codes | set(getattr(context,k)) for k in COURSE_FIELDS):
                next_context=candidate
        except (ValueError,KeyError,TypeError):
            # A malformed or oversized snapshot must not be persisted as facts.
            pass
    store.append_turn(conversation_id,snapshot['revision'],question,answer,next_context,payload=payload)
    return dict(payload=payload,answer=answer,saved=True)
