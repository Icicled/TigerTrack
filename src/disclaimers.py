"""Deterministic response notices, independent of any LLM."""
from __future__ import annotations

ACADEMIC_DISCLAIMER = (
    "TigerTrack provides informational assistance based on available published "
    "Towson University catalogs, policies, and transfer equivalency records. "
    "It does not provide personalized academic recommendations, official degree "
    "audits, or academic advising. Information may be incomplete or subject to "
    "change. Always consult your assigned academic advisor or the appropriate "
    "academic advising office before making final academic decisions."
)

PUBLIC_CHAT_NOTICE = (
    "Ask about published academic information or provide course-only histories "
    "using synthetic or instructor-approved data: course codes, completed or "
    "in-progress status, transfer courses, catalog year, major, and track. "
    "Do not enter names, student IDs, contact details, passwords, personal "
    "grades, GPA values, transcripts, or other confidential records. "
    "This application uses an external AI service; removing identifiers alone "
    "does not authorize sending actual private educational records."
)


def append_academic_disclaimer(answer: str, *, academic_response: bool) -> str:
    """Caller explicitly opts in for academic answers/referrals; not crises.

    This is not an output safety validator or a claim of factual accuracy.
    Add only after evidence/answer checks and any fallback have completed.
    """
    answer = answer.strip()
    if not academic_response or not answer:
        return answer
    if answer.endswith(ACADEMIC_DISCLAIMER):
        return answer
    return f"{answer}\n\n---\n\n{ACADEMIC_DISCLAIMER}"
