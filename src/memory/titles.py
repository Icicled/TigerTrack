"""Display-only titles; no academic reasoning or model calls."""
import re
from src.input_guard import check_input
from .context import explicit_codes


def safe_generated_title(value, question):
    # Fail softly: an invalid title must never prevent a valid academic answer.
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 80:
        return None
    value = value.strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ,&()'’–-]*", value):
        return None
    if not check_input(value).allowed or explicit_codes(value) - explicit_codes(question):
        return None
    return value


def fallback_title(route, context, result):
    if result.get('status') == 'ADVISOR_REQUIRED':
        return 'Academic advising question'
    intent = context.last_intent or route.get('intent')
    targets = ', '.join(context.target_courses[:2])
    if intent == 'PREREQUISITE_LOOKUP':
        return f'Prerequisites for {targets}' if targets else 'Prerequisite lookup'
    if intent == 'PREREQUISITE_ELIGIBILITY':
        return f'Prerequisite check for {targets}' if targets else 'Prerequisite eligibility'
    return {'DEGREE_REQUIREMENT_STATUS':'Degree requirements',
            'TRANSFER_EQUIVALENCY':'Transfer equivalencies',
            'TRANSFER_REQUIREMENT_MATCH':'Transfer requirement matching',
            'POLICY_INFORMATION':'Academic policy'}.get(intent, 'Academic question')
