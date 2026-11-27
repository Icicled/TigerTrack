"""Shared local screening for Streamlit entry points; no API calls."""
from src.input_guard import MAX_INPUT_CHARS, check_input
from src.disclaimers import PUBLIC_CHAT_NOTICE

ADVISING_NOTICE = (
    "TigerTrack provides academic information, not personalized academic "
    "recommendations, official degree audits, or academic advising. "
    "Always consult your assigned academic advisor or the appropriate "
    "academic advising office before making final academic decisions."
)
BASELINE_NOTICE = (
    "Baseline responses use model knowledge, not verified catalog retrieval. "
    "Check facts against official Towson University sources. " + ADVISING_NOTICE
)
ENHANCED_NOTICE = (
    "Academic results are based on the available published evidence when "
    "connected services provide it. Missing evidence or unconnected services "
    "cannot establish an official determination. " + ADVISING_NOTICE
)


# Compact UI copy. Full notices remain available in the sidebar.
SHORT_PRIVACY_NOTICE = (
    "External AI service. Use public, synthetic or instructor-approved course "
    "information only; no personal identifiers or private records."
)
SHORT_BASELINE_NOTICE = (
    "Not verified against catalogs. No personalized academic recommendations. "
    "Consult your assigned advisor or advising center before making decisions."
)
SHORT_ENHANCED_NOTICE = (
    "Based on available source evidence where provided, not official advising. "
    "No personalized academic recommendations. Consult your assigned advisor "
    "or advising center before making decisions."
)


def check_baseline_submission(question, student_information):
    """Screen both fields and their combined content, before trimming or API use."""
    if not isinstance(question, str) or not isinstance(student_information, str):
        return check_input(None)
    combined = question + ("\n" + student_information if student_information else "")
    joined = check_input(combined)
    if joined.status == "INPUT_TOO_LONG":
        return joined
    decisions = [check_input(question), joined]
    if student_information.strip():
        decisions.append(check_input(student_information))
    # Preserve crisis precedence across fields. A blank question is still invalid.
    for status in ("CRISIS_SUPPORT", "PRIVACY_BLOCKED", "INJECTION_BLOCKED",
                   "HARMFUL_REQUEST", "INPUT_TOO_LONG", "INVALID_INPUT"):
        for decision in decisions:
            if decision.status == status:
                return decision
    return joined
