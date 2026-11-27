"""Static, synthetic style demonstrations for the grounded response generator.

Examples are not university evidence. Selection uses validated result categories,
never a free-form user instruction or a separate model call.
"""
from __future__ import annotations

from src.prompt_loader import load_prompt, load_examples

PROMPT_VERSION = 'student-friendly-v11-final'

STYLE_INSTRUCTION = load_prompt("enhanced/personality.txt")

GENERAL_EXAMPLE = load_prompt("enhanced/general_example.txt")

EXAMPLES = load_examples("enhanced/few_shot_examples.json", required_keys={
    'advisor_difficulty',
    'advisor_unresponsive',
    'scope',
    'lookup',
    'met',
    'missing',
    'conditional',
    'unknown',
    'not_found',
    'historical',
    'transfer_match',
    'transfer',
    'clarify',
    'rag_general',
    'rag_lookup',
    'rag_prereq',
    'rag_degree',
    'rag_mixed',
    'rag_policy',
    'degree',
    'unavailable',
})


def select_example_keys(route: dict, result: object) -> tuple[str, ...]:
    """Select up to three examples; support mixed prerequisite outcomes."""
    status = result.get('status') if isinstance(result, dict) else None
    if status in {'RAG_EVIDENCE_RETRIEVED', 'RAG_PARTIAL_EVIDENCE'}:
        intent = route.get('intent')
        if route.get('additional_academic_intents'):
            intents = {intent, *route['additional_academic_intents']}
            keys = []
            if 'DEGREE_REQUIREMENT_STATUS' in intents and any(i.startswith('PREREQUISITE') for i in intents):
                keys.append('rag_mixed')
            if any(i.startswith('PREREQUISITE') for i in intents): keys.append('rag_prereq')
            if 'DEGREE_REQUIREMENT_STATUS' in intents: keys.append('rag_degree')
            if 'POLICY_INFORMATION' in intents: keys.append('rag_policy')
            return tuple(keys[:3])
        if intent == 'PREREQUISITE_LOOKUP': return ('rag_lookup', 'rag_prereq')
        if intent == 'PREREQUISITE_ELIGIBILITY': return ('rag_prereq',)
        if intent == 'DEGREE_REQUIREMENT_STATUS': return ('rag_degree',)
        return ('rag_policy',)
    if status in {'DEGREE_LOOKUP_RESULT', 'DEGREE_EVALUATION_RESULT'}:
        return ('degree',)
    if status == 'ADVISOR_REQUIRED':
        return ('advisor_difficulty', 'advisor_unresponsive')
    if status == 'OUT_OF_SCOPE':
        return ('scope',)
    if status == 'INSUFFICIENT_INFORMATION':
        return ('clarify',)
    if status == 'NOT_IMPLEMENTED':
        return ('unavailable',)
    if status in {'PREREQUISITE_LOOKUP_RESULT', 'PREREQUISITE_EVALUATION_RESULT'}:
        keys = []
        for course in result.get('courses', []):
            if not isinstance(course, dict):
                continue
            s = course.get('status')
            if s == 'NO_CATALOG_COVERAGE':
                key = 'historical'
            elif s == 'COURSE_NOT_FOUND':
                key = 'not_found'
            elif course.get('conditional_status') == 'SATISFIED_IF_MINIMUM_GRADE_MET' and s == 'UNDETERMINED':
                key = 'conditional'
            else:
                key = {'COURSE_FOUND': 'lookup', 'SATISFIED_ON_SUPPLIED_RECORD': 'met',
                       'NOT_SATISFIED_ON_SUPPLIED_RECORD': 'missing'}.get(s, 'unknown')
            if key not in keys:
                keys.append(key)
        # Prefer caveat-sensitive examples if a multi-course request has many statuses.
        priority = ('conditional', 'unknown', 'historical', 'not_found', 'missing', 'met', 'lookup')
        return tuple(k for k in priority if k in keys)[:3] or ('lookup',)
    if route.get('intent') in {'TRANSFER_EQUIVALENCY', 'TRANSFER_REQUIREMENT_MATCH'}:
        if isinstance(result, dict) and result.get('satisfied') is True:
            return ('transfer_match',)
        return ('transfer',)
    # Future degree/policy retrieval can add result-specific examples here.
    return ()


def build_style_instruction(route: dict, result: object) -> str:
    keys = select_example_keys(route, result)
    rag = isinstance(result, dict) and result.get('status') in {'RAG_EVIDENCE_RETRIEVED', 'RAG_PARTIAL_EVIDENCE'}
    general = EXAMPLES['rag_general'] if rag else GENERAL_EXAMPLE
    demos = '\n\n'.join(filter(None, [general, *(EXAMPLES[k] for k in keys)]))
    return STYLE_INSTRUCTION + '\n\nFICTIONAL STYLE EXAMPLES\n\n' + demos
