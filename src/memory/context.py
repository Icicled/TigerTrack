"""Bounded academic snapshot. No transcripts, grades or free-text memories."""
from __future__ import annotations
import re
import unicodedata
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.prompt_loader import load_prompt

COURSE_FIELDS = ('target_courses', 'source_courses', 'completed_courses', 'in_progress_courses', 'transfer_courses')
TRACKS = Literal['Business','Systems','Interface Design','Data Analytics','Data Analytics and AI']
ACADEMIC_INTENTS = Literal['PREREQUISITE_LOOKUP','PREREQUISITE_ELIGIBILITY','TRANSFER_EQUIVALENCY','TRANSFER_REQUIREMENT_MATCH','DEGREE_REQUIREMENT_STATUS','POLICY_INFORMATION']
CODE = re.compile(r'(?<![A-Z0-9])([A-Z]{2,6})\s*[- ]?\s*(\d{3}[A-Z]?)(?![A-Z0-9])')

def explicit_codes(text: str) -> set[str]:
    return {f'{m[1]} {m[2]}' for m in CODE.finditer(unicodedata.normalize('NFKC',text).upper())}

class AcademicContext(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)
    last_intent: ACADEMIC_INTENTS | None = None
    catalog_year: str | None = None
    course_catalog_year: str | None = None
    track: TRACKS | None = None
    transfer_institution: Literal['CCBC'] | None = None
    target_courses: list[str] = Field(default_factory=list,max_length=20)
    source_courses: list[str] = Field(default_factory=list,max_length=100)
    completed_courses: list[str] = Field(default_factory=list,max_length=100)
    in_progress_courses: list[str] = Field(default_factory=list,max_length=100)
    transfer_courses: list[str] = Field(default_factory=list,max_length=100)

    @field_validator(*COURSE_FIELDS)
    @classmethod
    def codes(cls, values):
        if any(not re.fullmatch(r'[A-Z]{2,6} \d{3}[A-Z]?', v) for v in values):
            raise ValueError('Memory accepts normalized course codes only.')
        return list(dict.fromkeys(values))

    @field_validator('catalog_year', 'course_catalog_year')
    @classmethod
    def year(cls, value):
        if value is not None and value not in {f'{i}-{i+1}' for i in range(2017,2027)}:
            raise ValueError('Unsupported memory catalog year.')
        return value

    @classmethod
    def from_route(cls, route):
        if route.get('safety_status') != 'CLEAR' or route.get('needs_clarification'):
            raise ValueError('Only resolved clear academic routes may update memory.')
        fields = {k:route.get(k,[]) for k in COURSE_FIELDS}
        # Never promote transfer or in-progress coursework to completed Towson credit.
        excluded = set(fields['transfer_courses']) | set(fields['source_courses']) | set(fields['in_progress_courses']) | set(route.get('concurrent_courses',[]))
        fields['completed_courses'] = [c for c in fields['completed_courses'] if c not in excluded]
        return cls(last_intent=route['intent'],catalog_year=route.get('catalog_year'),
                   course_catalog_year=route.get('course_catalog_year'),
                   track=route.get('track'),transfer_institution=route.get('transfer_institution'),**fields)


def normalize_context(context):
    if context is None:
        return None
    return AcademicContext.model_validate(context.model_dump() if isinstance(context,AcademicContext) else context)


def validate_context_resolution(request, question, context):
    """Inherited codes must keep their roles; explicit current codes can change roles.
    Semantic reference resolution and corrections still depend on parser accuracy.
    Same-term concurrency never inherits from a prior turn.
    """
    current = explicit_codes(question)
    for field in COURSE_FIELDS + ('concurrent_courses',):
        allowed = current | set(getattr(context,field,[]))
        if set(getattr(request,field)) - allowed:
            return False
    # A remembered course may be referenced but not moved to another role without
    # a new explicit mention. No general course-code list is a completion record.
    known = current | set().union(*(set(getattr(context,k)) for k in COURSE_FIELDS))
    if set(request.course_codes)-known:
        return False
    return True

CONTEXT_INSTRUCTION = load_prompt("enhanced/conversation_context.txt")
