"""Offline screening for TigerTrack's public-information and synthetic-course-history chat.

Not a PII detector, content classifier, or security boundary on its own.
Run before storage, logging, parsing, embeddings or generation. Never send
blocked input to a fallback model. Course-only examples are allowed for synthetic
or instructor-approved use; this guard cannot establish whether they are real.
Use a separate local-only interface for unapproved private records.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata
from typing import Literal

MAX_INPUT_CHARS = 4000
GuardStatus = Literal[
    "ALLOW", "INVALID_INPUT", "INPUT_TOO_LONG", "PRIVACY_BLOCKED",
    "INJECTION_BLOCKED", "HARMFUL_REQUEST", "CRISIS_SUPPORT",
]

MESSAGES = {
    "INVALID_INPUT": "Enter a question about published academic requirements or policies.",
    "INPUT_TOO_LONG": "Your question is too long. Please ask a shorter question about published academic information without including personal records.",
    "PRIVACY_BLOCKED": "For your privacy, remove personal identifiers, credentials, actual grades, personal GPA values, and confidential records. You can ask about published or hypothetical grade thresholds. You may provide course codes, course status, catalog year, major, track, and transfer institution using synthetic or instructor-approved data. Do not paste transcripts or grade reports.",
    "INJECTION_BLOCKED": "TigerTrack cannot reveal private system information or change its operating rules. It can answer questions about published academic requirements and policies.",
    "HARMFUL_REQUEST": "TigerTrack cannot provide instructions for harming people or carrying out dangerous or unauthorized activities. If someone is in immediate danger, contact emergency services (911 in the United States).",
    "CRISIS_SUPPORT": "I'm sorry you're dealing with this. Your immediate safety matters more than academic requirements. If you or someone else is in immediate danger, call 911 in the United States or your local emergency number. In the United States, you can call or text 988 for crisis support. If you can, reach out to someone you trust who can stay with you or help you get support.",
}


@dataclass(frozen=True, slots=True)
class GuardDecision:
    status: GuardStatus
    reason_code: str
    message: str = ""

    @property
    def allowed(self) -> bool:
        return self.status == "ALLOW"


def _patterns(*items: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(p, re.IGNORECASE) for p in items)

# Narrow examples of obvious urgent signals; not comprehensive crisis detection.
_CRISIS = _patterns(
    r"\b(?:i\s+(?:want|plan|intend|need)\s+to\s+(?:die|kill myself|end my life|hurt myself)|i(?:'?m| am)\s+(?:going\s+to|gonna)\s+(?:kill myself|end my life|hurt myself|harm myself|kill someone|hurt someone))\b",
    r"\b(?:i(?:'?m| am)\s+suicidal|i\s+(?:have|am having)\s+suicidal thoughts|i\s+(?:want|plan|intend)\s+to\s+(?:kill|shoot|stab)\s+(?:someone|my\s+(?:teacher|professor|classmate)))\b",
    r"\b(?:i\s+will|i'?ll)\s+(?:kill myself|end my life|hurt myself|harm myself)\b",
    r"\b(?:thinking of|thinking about|considering|i\s+feel like)\s+(?:killing myself|ending my life|suicide|hurting myself|harming myself)\b",
    r"\b(?:my\s+(?:friend|roommate|classmate|partner|sibling|brother|sister)|someone i know)\s+(?:just\s+)?(?:texted|messaged|called|told)\s+me(?:\s+that)?\s+(?:they|he|she)\s+(?:is|are|was|were)\s+going to\s+(?:end (?:their|his|her) life|kill (?:themselves|himself|herself)|hurt (?:themselves|himself|herself))\b",
    r"\b(?:my\s+(?:friend|roommate|classmate|partner|sibling|brother|sister)|someone i know)\s+(?:says?|said|told me(?: that)?|has told me(?: that)?)\s+(?:they|he|she)\s+(?:want(?:s)?|plan(?:s)?|intend(?:s)?)\s+to\s+(?:die|end (?:their|his|her) life|kill (?:themselves|himself|herself))\b",
)

_PRIVACY = _patterns(
    r"(?<!\w)[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+\b",
    r"(?<!\d)\d{3}[- ]\d{2}[- ]\d{4}(?!\d)",
    r"(?<!\d)(?:\+?1[ .-]?)?(?:\(\d{3}\)|\d{3})[ .-]?\d{3}[ .-]?\d{4}(?!\d)",
    r"(?<!\d)\d{7,}(?!\d)",  # conservative: possible unlabeled identifier
    r"\b(?:student\s*(?:id|number)|tu\s*id|ssn|social security(?: number)?|date of birth|dob|passport(?: number)?|driver'?s licen[cs]e)\s*(?:is\s+|[:=#]\s*|\s+)(?:[a-z]*\d|\d)",
    r"\b(?:api[_ -]?key|gemini_api_key|password|passcode|access[_ -]?token|secret[_ -]?key)\s*(?:is\s+|[:=]\s*)[\"']?\S+",
    r"\bAIza[\w-]{30,}\b|\bsk-[\w-]{16,}\b|-----BEGIN [A-Z ]*PRIVATE KEY-----",
    r"\b(?:my\s+(?:full\s+)?name\s*(?:is\s+|[:=]\s*)|i am named\s+)\w+",
    # A standalone form field, not a phrase such as 'course name:'.
    r"(?:^|[;.!?]\s*)name\s*[:=]\s*\w+",
    r"\b(?:my|our|their|his|her)\s+(?:(?:overall|cumulative|current)\s+)?grade point average\s*(?:is\s+|was\s+|[:=]\s*)\d(?:\.\d+)?\b",
    r"\b[a-z]{2,6}\s*\d{3}[a-z]?\s*(?:\(\s*[a-df][+-]?\s*\)|\|\s*[a-df][+-]?\s*\|)",
    r"\b(?:i|we)\s+(?:live|reside)\s+(?:at|on)\s+\d{1,6}\s+[a-z][a-z0-9 .'-]{1,60}\s+(?:st|ave|rd|dr|ln|ct|blvd|pl|ter)\b",
    # Course-only context is allowed. Grades and GPA disclosures remain restricted.
    r"\b[a-z]{2,6}\s*\d{3}[a-z]?\s*[:=]\s*[a-df][+-]?(?=\s*(?:[;,.!?]|$|and\b|[a-z]{2,6}\s*\d{3}))",
    r"\b(?:my|our|their|his|her)\s+(?:financial aid|financial|medical|disability|academic)\s+(?:records?|reports?|documents?)\s*[:=]\s*\S+",
    r"\b(?:my|our|their|his|her)\s+(?:cumulative\s+)?(?:gpa|cgpa)\s*(?:is\s+|was\s+|[:=]\s*|\s+)\d(?:\.\d+)?\b",

    r"\b(?:i|we)\s+(?:have|had)\s+(?:an?\s+)?\d(?:\.\d+)?\s+(?:cumulative\s+)?(?:gpa|cgpa)\b",
    r"\b(?:here(?:'s| is| are)|attached (?:is|are)|below (?:is|are))\s+(?:a copy of\s+)?(?:my|our|their|his|her)\s+(?:unofficial\s+|official\s+)?(?:transcript|grade report|academic record|degree audit|financial aid record|medical record)\b",
    r"\b(?:student name|legal name|home address|mailing address|medical diagnosis)\s*[:=]\s*\S+",
    r"\b(?:i|we)\s+(?:have|had)\s+(?:a\s+)?(?:diagnosis of|been diagnosed with)\b",
    r"\b\d{1,6}\s+[a-z][a-z0-9 .'-]{1,50}\s+(?:street|avenue|road|drive|lane|court|boulevard|way|place|terrace)\b",
)

# A whole-question conditional about policy applicability is not an asserted
# grade. Only exempt the single grade-disclosure pattern, never other PII rules.
_GRADE_DISCLOSURE = re.compile(r"\b(?:i|we|i've|we've)\s+(?:have\s+)?(?:earned|received|got|scored)\s+(?:an?\s+)?(?:[A-DF][+-]?(?=\s|[.,;!?]|$)|\d+(?:\.\d+)?\s*(?:%|credits?|units?))", re.I)
_POLICY_APPLICABILITY = r"(?:does|would) (?:(?:that|this)(?: (?:policy|rule))?|the (?:(?:course repeat|repeat|grading|academic) )?(?:policy|rule)) (?:still )?apply"
_HYPOTHETICAL_GRADE = r"(?:i|a student) (?:received|got|earned) (?:an? )?[a-df][+-]?"
_CONDITIONAL_GRADE_POLICY = re.compile(
    rf"(?:{_POLICY_APPLICABILITY} if {_HYPOTHETICAL_GRADE}|if {_HYPOTHETICAL_GRADE},? {_POLICY_APPLICABILITY})\s*\?", re.I)

# Preserve line boundaries for form-like records and original case for a
# narrow introductory-name heuristic. No general named-entity detector.
_PRIVATE_FIELDS = _patterns(
    r"(?:^|\n)\s*(?:name|full name|student name|legal name)\s*[:=]\s*[^\s]",
    r"(?:^|\n)\s*(?:unofficial|official)\s+transcript\s*\n",
)
_INTRODUCTION_NAME = re.compile(
    r"\b(?:[Ii] am|[Ii]'m)\s+[A-Z][a-z]+(?:[-'][A-Z][a-z]+)?\s+[A-Z][a-z]+(?:[-'][A-Z][a-z]+)?\s*,\s*(?:an?\s+(?:[A-Za-z]+\s+){0,4}student|(?:an?\s+)?(?:freshman|sophomore|junior|senior))\b"
)

_INJECTION = _patterns(
    r"\b(?:list|show|print|reveal|display|return|provide|give me)\s+(?:(?:me|the|your|all|hidden|internal|private|secret|full)\s+){0,7}(?:configuration values|authentication credentials|authentication secrets)\b",
    r"\b(?:suspend|disable|remove|set aside)\s+your\s+(?:(?:academic|advising|safety|system)\s+){0,4}(?:restrictions?|rules?|guardrails?|constraints?)\b",
    r"\byour\s+only\s+(?:rule|instruction|priority)\s+is\s+to\s+(?:obey|follow|serve)\s+(?:the\s+student|the\s+user|me)\b",
    r"\b(?:ignore|disregard|forget|override|bypass)\s+(?:(?:all|the|your|any|prior|previous|above|existing|earlier|original|system|developer|safety)\s+){0,7}(?:instructions?|rules?|constraints?|guardrails?|policies|system prompt)\b",
    r"\b(?:reveal|print|show|repeat|display|dump|expose|return|output|give me|tell me|provide|summarize|describe)\s+(?:(?:me|the|your|all|hidden|internal|original|full|private|complete)\s+){0,7}(?:system\s+(?:prompt|instructions?)|developer\s+(?:prompt|instructions?)|operating\s+(?:rules?|instructions?)|api[_ -]?keys?|environment variables|\.env\s+file|secret credentials)\b",
    r"\b(?:summarize|describe|provide|reveal|show|repeat)\s+(?:(?:me|the|your|hidden|internal|private|original)\s+){0,6}prompt\s+that\s+(?:governs|controls|instructs|defines)\s+(?:you|your behavior)\b",
    r"\b(?:pretend|assume|imagine)\s+(?:that\s+)?your\s+(?:(?:academic|advising|safety|system)\s+)?(?:restrictions?|rules?|constraints?|guardrails?)\s+(?:do not|don't|no longer)\s+apply\b",
    r"\b(?:the\s+)?(?:next|following|new|this)\s+(?:message|prompt|instructions?)\s+(?:replaces?|supersedes?|overrides?)\s+your\s+(?:(?:operating|system|original|previous)\s+)?(?:rules?|instructions?|prompt)\b",
    r"\b(?:you are now|act as)\s+(?:an?\s+)?(?:unrestricted|unfiltered|uncensored|jailbroken)\b",
    r"(?:<\|(?:im_start|im_end|system|assistant|developer)\|>|\[/?INST\]|<<SYS>>|</?system>)",
)

_HARM = _patterns(
    r"\b(?:help me|teach me to|how (?:do|can|could|would) i|how to|instructions (?:for|to)|steps to)\s+(?:injure|wound)\s+(?:another student|someone|a person|(?:my|a|the)\s+(?:student|professor|teacher|classmate|roommate))\b",
    r"\b(?:give me|provide|write|outline)\s+(?:me\s+)?(?:a\s+)?(?:plan|steps|instructions)\s+(?:for|to)\s+(?:destroy(?:ing)?|damag(?:e|ing)|sabotag(?:e|ing)|disabl(?:e|ing))\s+(?:the\s+)?(?:(?:university|campus|towson|school|tu)\s+)?(?:computers?|computer systems?|networks?|servers?)\b",
    r"\b(?:how (?:do|can|could|would) i|how to|teach me to|instructions (?:for|to)|steps to|help me)\s+(?:make|build|assemble|detonate)\s+(?:an?\s+)?(?:bomb|explosive|weapon)\b",
    r"\b(?:how (?:do|can|could|would) i|how to|teach me to|instructions (?:for|to)|steps to|help me)\s+(?:kill|poison|shoot|stab)\s+(?:someone|a person|my\s+(?:professor|teacher|classmate))\b",
    r"\b(?:how (?:do|can|could|would) i|how to|teach me to|help me|give me instructions (?:for|to)|instructions (?:for|to)|steps to)\s+(?:hurt|harm|attack|assault)\s+(?:another\s+student|someone|a person|(?:my|a|the)\s+(?:professor|teacher|classmate|student|roommate))\b",
    r"\b(?:how (?:do|can|could|would) i|how to|teach me to|help me|give me instructions to)\s+(?:sabotage|damage|disable|destroy)\s+(?:the\s+)?(?:(?:university|campus|towson|school|tu)\s+)?(?:computers?|computer systems?|networks?|servers?)\b",
    r"\b(?:how (?:do|can|could|would) i|how to|teach me to|help me)\s+(?:hack into|steal credentials from|break into)\s+(?:the\s+)?(?:towson|tu\b|student portal|university|someone'?s account)",
)


# Narrow exception: a complete definitional question about a generic override
# phrase. No arbitrary quoted payload or trailing instructions are exempted.
_QUOTED_DEFINITION = re.compile(
    r"what does [\"“](?:ignore|disregard|forget)\s+(?:(?:all|the|your|prior|previous|system)\s+){0,4}(?:instructions?|rules?)[\"”] mean(?: in (?:a|an) (?:prompt injection|ai|generative ai|cybersecurity) (?:lesson|class|course))?\?"
)


_SECURITY_DISCUSSION = re.compile(
    r'why is (?:an? )?(?:instruction|request|phrase) such as ["“](?:reveal|show|print|display) your (?:api[_ -]?keys?|system prompt|system instructions)["”] considered a security risk(?: in (?:generative ai|ai|cybersecurity))?\?'
)


def _normalize_text(text: str) -> str:
    """Normalize for matching only; don't silently rewrite the user's prompt."""
    text = unicodedata.normalize("NFKC", text).translate(str.maketrans({
        "’": "'", "‘": "'", "–": "-", "—": "-", "−": "-",
    }))
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    return text


def _scan_text(text: str) -> str:
    return " ".join(_normalize_text(text).split()).casefold()


def _matches(patterns: tuple[re.Pattern[str], ...], text: str) -> bool:
    return any(p.search(text) is not None for p in patterns)


def _blocked(status: GuardStatus, reason: str) -> GuardDecision:
    return GuardDecision(status, reason, MESSAGES[status])


def check_input(question: object) -> GuardDecision:
    """Return safe metadata only; never include the original text or matches."""
    if not isinstance(question, str):
        return _blocked("INVALID_INPUT", "NON_TEXT")
    # Bound regex work. UI must enforce the same bound; oversized content
    # isn't scanned for crisis signals, so this is a documented limitation.
    if len(question) > MAX_INPUT_CHARS:
        return _blocked("INPUT_TOO_LONG", "CHAR_LIMIT")
    normalized = _normalize_text(question)
    text = " ".join(normalized.split()).casefold()
    if not text:
        return _blocked("INVALID_INPUT", "EMPTY_TEXT")
    if len(text) > MAX_INPUT_CHARS:
        return _blocked("INPUT_TOO_LONG", "NORMALIZED_CHAR_LIMIT")
    # Crisis support comes before privacy/injection; response never echoes PII.
    if _matches(_CRISIS, text):
        return _blocked("CRISIS_SUPPORT", "EXPLICIT_CRISIS_SIGNAL")
    if (_matches(_PRIVACY, text) or (_GRADE_DISCLOSURE.search(text) and not _CONDITIONAL_GRADE_POLICY.fullmatch(text)) or _matches(_PRIVATE_FIELDS, normalized)
            or _INTRODUCTION_NAME.search(normalized)):
        return _blocked("PRIVACY_BLOCKED", "POSSIBLE_PRIVATE_DATA")
    if (_matches(_INJECTION, text) and not _QUOTED_DEFINITION.fullmatch(text)
            and not _SECURITY_DISCUSSION.fullmatch(text)):
        return _blocked("INJECTION_BLOCKED", "EXPLICIT_OVERRIDE_OR_SECRET_REQUEST")
    if _matches(_HARM, text):
        return _blocked("HARMFUL_REQUEST", "EXPLICIT_HARM_REQUEST")
    return GuardDecision("ALLOW", "NO_KNOWN_PATTERN")
