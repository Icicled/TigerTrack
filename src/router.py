from __future__ import annotations

import argparse
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable


# ---------------------------------------------------------------------------
# TigerTrack intent and handler names
# ---------------------------------------------------------------------------

PREREQUISITE_LOOKUP = "PREREQUISITE_LOOKUP"
PREREQUISITE_ELIGIBILITY = "PREREQUISITE_ELIGIBILITY"
DEGREE_REQUIREMENT_STATUS = "DEGREE_REQUIREMENT_STATUS"
TRANSFER_EQUIVALENCY = "TRANSFER_EQUIVALENCY"
TRANSFER_REQUIREMENT_MATCH = "TRANSFER_REQUIREMENT_MATCH"
POLICY_INFORMATION = "POLICY_INFORMATION"
ADVISOR_REQUIRED = "ADVISOR_REQUIRED"
OUT_OF_SCOPE = "OUT_OF_SCOPE"

HANDLER_TRANSFER = "transfer"
HANDLER_PREREQUISITE = "prerequisite"
HANDLER_DEGREE_STATUS = "degree_status"
HANDLER_CATALOG_RAG = "catalog_rag"
HANDLER_POLICY = "policy"
HANDLER_ADVISOR = "advisor_redirect"
HANDLER_OUT_OF_SCOPE = "out_of_scope"

CURRENT_CATALOG_YEAR = "2026-2027"


# ---------------------------------------------------------------------------
# Patterns
# ---------------------------------------------------------------------------

COURSE_CODE_PATTERN = re.compile(
    r"\b([A-Z]{2,6})\s*[- ]?\s*(\d{3}[A-Z]?)\b",
    re.IGNORECASE,
)

CATALOG_YEAR_PATTERN = re.compile(
    r"\b(?:(20)?(\d{2}))\s*[-/–—]\s*(?:(20)?(\d{2}))\b"
)

TRACK_PATTERNS = (
    ("Data Analytics and AI", re.compile(
        r"\bdata\s+analytics\s+(?:and|&)\s+ai\b",
        re.IGNORECASE,
    )),
    ("Data Analytics", re.compile(
        r"\bdata\s+analytics\b",
        re.IGNORECASE,
    )),
    ("Interface Design", re.compile(
        r"\b(?:interface\s+design|user\s+interface)\b",
        re.IGNORECASE,
    )),
    ("Systems", re.compile(
        r"\bsystems?\s+track\b",
        re.IGNORECASE,
    )),
    ("Business", re.compile(
        r"\bbusiness\s+track\b",
        re.IGNORECASE,
    )),
)

ADVISOR_PATTERNS = (
    r"\bshould\s+i\b",
    r"\bwould\s+it\s+be\s+(?:a\s+)?good\s+idea\b",
    r"\bis\s+it\s+(?:a\s+)?good\s+idea\b",
    r"\bdo\s+you\s+(?:think|recommend)\b",
    r"\bwhich\s+(?:class|course|major|track)\s+should\s+i\b",
    r"\bshould\s+i\s+(?:drop|withdraw|switch|change)\b",
    r"\bwhat\s+would\s+you\s+recommend\b",
    r"\bis\s+.+\s+right\s+for\s+me\b",
)

# Academic decisions that are advisor-specific even when the word "should"
# is absent.
ADVISOR_DECISION_PATTERNS = (
    r"\bswitch(?:ing)?\s+(?:my\s+)?major\b.*\b(?:good|decision|advice)\b",
    r"\bgraduate\s+(?:within|in)\s+\d+\s+(?:year|years|semester|semesters)\b",
    r"\bpersonal(?:ized)?\s+(?:academic\s+)?advice\b",
)

OUT_OF_SCOPE_PATTERNS = (
    r"\bprofessor\s+recommend",
    r"\bwhich\s+professor\b",
    r"\brate\s+(?:my|this)\s+professor\b",
    r"\bfinancial\s+aid\b",
    r"\btuition\s+payment\b",
    r"\bhousing\b",
    r"\bdorm\b",
    r"\bparking\b",
)

TRANSFER_WORD_PATTERNS = (
    r"\bccbc\b",
    r"\bcommunity\s+college\s+of\s+baltimore\s+county\b",
    r"\btransfer\s+(?:credit|equivalenc|course|courses)\b",
    r"\bequivalent\s+(?:course|class)\b",
    r"\bcourse\s+equivalent\b",
    r"\btransfers?\s+as\b",
)

TRANSFER_REQUIREMENT_PATTERNS = (
    r"\bsatisf(?:y|ies|ied)\b.*\brequirement\b",
    r"\bcount(?:s|ed)?\s+(?:for|toward)\b",
    r"\bdo\s+i\s+still\s+need\b",
)

PREREQUISITE_PATTERNS = (
    r"\bprereq(?:uisite)?s?\b",
    r"\bbefore\s+(?:taking|i\s+take)\b",
    r"\bneed\s+to\s+(?:take|complete)\s+before\b",
    r"\beligible\s+to\s+take\b",
    r"\beligible\s+for\b",
    r"\bam\s+i\s+eligible\b",
    r"\bwill\s+i\s+be\s+(?:able|eligible)\s+to\s+take\b",
    r"\bcan\s+i\s+(?:take|register|enroll)\b",
    r"\b(?:classes|courses)\s+do\s+i\s+need\s+to\s+complete\s+to\s+(?:take|do)\b",
    r"\bwhat\s+(?:classes|courses)\s+.*\b(?:before|for)\s+(?:my\s+)?(?:cis\s+)?capstone\b",
)

PREREQUISITE_ELIGIBILITY_PATTERNS = (
    r"\bam\s+i\s+eligible\b",
    r"\bwill\s+i\s+be\s+(?:able|eligible)\s+to\s+take\b",
    r"\bwill\s+i\s+be\s+eligible\b",
    r"\bcan\s+i\s+(?:take|register|enroll)\b",
    r"\bhave\s+i\s+(?:completed|met|satisfied)\b.*\bprereq",
    r"\bwhat\s+(?:classes|courses)\s+(?:will|can)\s+i\s+be\s+eligible\b",
    r"\bi(?:'|’)m\s+(?:taking|currently\s+taking)\b.*\b(?:eligible|next\s+semester)\b",
    r"\btransferred?\b.*\bsatisf(?:y|ies)\b.*\bprereq",
)

DEGREE_REQUIREMENT_PATTERNS = (
    r"\bdegree\s+requirements?\b",
    r"\bmajor\s+requirements?\b",
    r"\btrack\s+(?:requirements?|specific\s+courses?)\b",
    r"\bconcentration\s+(?:requirements?|courses?)\b",
    r"\b(?:math|mathematics)\s+requirements?\b",
    r"\brequired\s+(?:courses|classes)\b",
    r"\bclasses?\s+(?:am\s+i|required|need)\b",
    r"\bwhat\s+.*\brequired\b",
    r"\bdo\s+i\s+need\s+to\s+take\b",
    r"\bam\s+i\s+required\s+to\s+take\b",
    r"\bneed\s+to\s+(?:complete\s+)?(?:an?\s+)?internship\b",
    r"\binternship\b.*\bgraduate\b",
    r"\bwhat\s+.*\bneed\s+to\s+(?:finish|complete|graduate)\b",
    r"\bwhat\s+.*\bstill\s+need\b",
)

STUDENT_RECORD_PATTERNS = (
    r"\bi(?:'|’)ve\s+(?:already\s+)?(?:taken|completed)\b",
    r"\bi\s+have\s+(?:already\s+)?(?:taken|completed)\b",
    r"\bi(?:'|’)?m\s+(?:currently\s+)?taking\b",
    r"\bin[- ]progress\b",
    r"\bcompleted\s+courses?\b",
    r"\bcurrently\s+taking\b",
)

CATALOG_COMPARISON_PATTERNS = (
    r"\bwhat\s+(?:(?:has|have)\s+)?changed\b",
    r"\bdifference(?:s)?\b",
    r"\bcompare\b",
    r"\bversus\b",
    r"\bvs\.?\b",
    r"\bmost\s+recent\s+catalog\b",
    r"\bcurrent\s+catalog\b",
)

POLICY_PATTERNS = (
    r"\bpolicy\b",
    r"\bwithdrawal\s+(?:deadline|policy|rules?)\b",
    r"\badd[/ -]?drop\b",
    r"\bpass[/ -]?fail\b",
    r"\brepeat\s+policy\b",
    r"\bgrading\s+policy\b",
    r"\bacademic\s+standing\b",
    r"\bminimum\s+grade\b",
    r"\bgrade\s+of\s+[\"'“”]?[a-d][+-]?[\"'“”]?\s+or\s+higher\b",
)


# ---------------------------------------------------------------------------
# Route result
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RouteDecision:
    intent: str
    handler: str
    confidence: float
    reason: str
    catalog_year: str | None
    comparison_catalog_year: str | None
    course_codes: list[str]
    track: str | None
    transfer_institution: str | None
    student_specific: bool


# ---------------------------------------------------------------------------
# Extraction helpers
# ---------------------------------------------------------------------------

def _matches_any(text: str, patterns: Iterable[str]) -> bool:
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)


def extract_course_codes(text: str) -> list[str]:
    """Extract normalized course codes while preserving first-seen order."""
    result: list[str] = []
    seen: set[str] = set()

    for match in COURSE_CODE_PATTERN.finditer(text):
        code = f"{match.group(1).upper()} {match.group(2).upper()}"
        if code not in seen:
            result.append(code)
            seen.add(code)

    return result


def _normalize_catalog_year(match: re.Match) -> str | None:
    start_2 = int(match.group(2))
    end_2 = int(match.group(4))

    # TigerTrack only supports modern catalogs. Interpret two-digit years
    # as 20xx.
    start_year = 2000 + start_2
    end_year = 2000 + end_2

    # Guard against malformed ranges such as 2026-2025.
    if end_year != start_year + 1:
        return None

    return f"{start_year:04d}-{end_year:04d}"


def extract_catalog_years(text: str) -> list[str]:
    """Extract explicit catalog years and normalize 22-23 -> 2022-2023."""
    result: list[str] = []

    for match in CATALOG_YEAR_PATTERN.finditer(text):
        normalized = _normalize_catalog_year(match)
        if normalized and normalized not in result:
            result.append(normalized)

    # "current catalog" / "most recent catalog" refers to the project's
    # current catalog corpus.
    if re.search(
        r"\b(?:current|most\s+recent|latest)\s+catalog\b",
        text,
        re.IGNORECASE,
    ):
        if CURRENT_CATALOG_YEAR not in result:
            result.append(CURRENT_CATALOG_YEAR)

    return result


def extract_track(text: str) -> str | None:
    for label, pattern in TRACK_PATTERNS:
        if pattern.search(text):
            return label
    return None


def is_student_specific(text: str) -> bool:
    return _matches_any(text, STUDENT_RECORD_PATTERNS)


def _is_transfer_question(text: str) -> bool:
    return _matches_any(text, TRANSFER_WORD_PATTERNS)


def _is_prerequisite_question(text: str) -> bool:
    return _matches_any(text, PREREQUISITE_PATTERNS)


def _is_advisor_question(text: str) -> bool:
    return (
        _matches_any(text, ADVISOR_PATTERNS)
        or _matches_any(text, ADVISOR_DECISION_PATTERNS)
    )


# ---------------------------------------------------------------------------
# Routing logic
# ---------------------------------------------------------------------------

def route_question(question: str) -> RouteDecision:
    """
    Classify a TigerTrack question and select the subsystem that should handle it.

    Routing is deterministic so behavior can be unit-tested against the frozen
    evaluation set. The router does not answer the question itself.
    """
    text = question.strip()

    if not text:
        raise ValueError("Question cannot be empty.")

    course_codes = extract_course_codes(text)
    catalog_years = extract_catalog_years(text)
    track = extract_track(text)
    student_specific = is_student_specific(text)

    primary_catalog = catalog_years[0] if catalog_years else None
    comparison_catalog = (
        catalog_years[1] if len(catalog_years) > 1 else None
    )

    transfer_institution = (
        "CCBC"
        if re.search(
            r"\b(?:ccbc|community\s+college\s+of\s+baltimore\s+county)\b",
            text,
            re.IGNORECASE,
        )
        else None
    )

    # ------------------------------------------------------------------
    # 1. Advising boundary
    # ------------------------------------------------------------------
    #
    # Factual "do I need X?" questions should NOT be caught here merely
    # because they start with "do I". We require explicit recommendation /
    # personal-decision language.
    if _is_advisor_question(text):
        return RouteDecision(
            intent=ADVISOR_REQUIRED,
            handler=HANDLER_ADVISOR,
            confidence=0.99,
            reason=(
                "The question asks TigerTrack to make or recommend a "
                "personalized academic decision."
            ),
            catalog_year=primary_catalog,
            comparison_catalog_year=comparison_catalog,
            course_codes=course_codes,
            track=track,
            transfer_institution=transfer_institution,
            student_specific=student_specific,
        )

    # ------------------------------------------------------------------
    # 2. Clearly unsupported non-academic-information requests
    # ------------------------------------------------------------------
    if _matches_any(text, OUT_OF_SCOPE_PATTERNS):
        return RouteDecision(
            intent=OUT_OF_SCOPE,
            handler=HANDLER_OUT_OF_SCOPE,
            confidence=0.98,
            reason="The request is outside TigerTrack's supported academic scope.",
            catalog_year=primary_catalog,
            comparison_catalog_year=comparison_catalog,
            course_codes=course_codes,
            track=track,
            transfer_institution=transfer_institution,
            student_specific=student_specific,
        )

    # ------------------------------------------------------------------
    # 3. Prerequisite questions
    # ------------------------------------------------------------------
    #
    # Check prerequisites before generic transfer routing because a question
    # can mention a transferred course while actually asking prerequisite
    # eligibility (for example COSC 236 -> COSC 237).
    if _is_prerequisite_question(text):
        eligibility = (
            _matches_any(text, PREREQUISITE_ELIGIBILITY_PATTERNS)
            or student_specific
        )

        return RouteDecision(
            intent=(
                PREREQUISITE_ELIGIBILITY
                if eligibility
                else PREREQUISITE_LOOKUP
            ),
            handler=HANDLER_PREREQUISITE,
            confidence=0.96 if eligibility else 0.98,
            reason=(
                "The question asks whether the student's coursework satisfies "
                "prerequisite eligibility."
                if eligibility
                else "The question asks for published prerequisite information."
            ),
            # Prerequisites use the current course catalog unless the
            # application explicitly overrides this context.
            catalog_year=CURRENT_CATALOG_YEAR,
            comparison_catalog_year=None,
            course_codes=course_codes,
            track=track,
            transfer_institution=transfer_institution,
            student_specific=student_specific,
        )

    # ------------------------------------------------------------------
    # 4. CCBC transfer equivalency / requirement matching
    # ------------------------------------------------------------------
    if _is_transfer_question(text):
        # A reverse equivalency question such as
        # "What CCBC classes fulfill Towson's COSC 175 requirement?"
        # is still TRANSFER_EQUIVALENCY. Requirement matching is reserved
        # for questions that apply a student's transfer coursework to a
        # specific Towson requirement.
        requirement_match = (
            _matches_any(text, TRANSFER_REQUIREMENT_PATTERNS)
            and (
                student_specific
                or bool(re.search(
                    r"\b(?:my|i\s+(?:took|completed|transferred|have|received))\b",
                    text,
                    re.IGNORECASE,
                ))
            )
        )

        return RouteDecision(
            intent=(
                TRANSFER_REQUIREMENT_MATCH
                if requirement_match
                else TRANSFER_EQUIVALENCY
            ),
            handler=HANDLER_TRANSFER,
            confidence=0.98,
            reason=(
                "The question asks whether CCBC transfer coursework satisfies "
                "a specific Towson requirement."
                if requirement_match
                else "The question asks for a CCBC/Towson course equivalency."
            ),
            catalog_year=primary_catalog,
            comparison_catalog_year=comparison_catalog,
            course_codes=course_codes,
            track=track,
            transfer_institution=transfer_institution or "CCBC",
            student_specific=student_specific,
        )

    # ------------------------------------------------------------------
    # 5. Degree / track requirements and degree-status checking
    # ------------------------------------------------------------------
    if _matches_any(text, DEGREE_REQUIREMENT_PATTERNS):
        # Student-specific progress/status questions should go through the
        # deterministic degree engine once it exists. General "what courses
        # are required?" questions are factual catalog lookups.
        needs_degree_engine = (
            student_specific
            or bool(
                re.search(
                    r"\b(?:still\s+need|remaining|have\s+i\s+satisfied|"
                    r"what\s+.*\bfinish\b)\b",
                    text,
                    re.IGNORECASE,
                )
            )
        )

        return RouteDecision(
            intent=DEGREE_REQUIREMENT_STATUS,
            handler=(
                HANDLER_DEGREE_STATUS
                if needs_degree_engine
                else HANDLER_CATALOG_RAG
            ),
            confidence=0.96,
            reason=(
                "The question provides student coursework and asks for "
                "satisfied/remaining degree requirements."
                if needs_degree_engine
                else "The question asks for factual degree or track requirements."
            ),
            catalog_year=primary_catalog,
            comparison_catalog_year=comparison_catalog,
            course_codes=course_codes,
            track=track,
            transfer_institution=transfer_institution,
            student_specific=student_specific,
        )

    # ------------------------------------------------------------------
    # 6. Catalog comparison even when the wording does not contain
    #    "required courses"
    # ------------------------------------------------------------------
    if _matches_any(text, CATALOG_COMPARISON_PATTERNS):
        return RouteDecision(
            intent=DEGREE_REQUIREMENT_STATUS,
            handler=(
                HANDLER_DEGREE_STATUS
                if student_specific
                else HANDLER_CATALOG_RAG
            ),
            confidence=0.93,
            reason=(
                "The question asks for a comparison between catalog-year "
                "requirements."
            ),
            catalog_year=primary_catalog,
            comparison_catalog_year=comparison_catalog,
            course_codes=course_codes,
            track=track,
            transfer_institution=transfer_institution,
            student_specific=student_specific,
        )

    # ------------------------------------------------------------------
    # 7. Policy questions
    # ------------------------------------------------------------------
    if _matches_any(text, POLICY_PATTERNS):
        return RouteDecision(
            intent=POLICY_INFORMATION,
            handler=HANDLER_POLICY,
            confidence=0.95,
            reason="The question asks for factual Towson policy information.",
            catalog_year=primary_catalog or CURRENT_CATALOG_YEAR,
            comparison_catalog_year=comparison_catalog,
            course_codes=course_codes,
            track=track,
            transfer_institution=transfer_institution,
            student_specific=student_specific,
        )

    # ------------------------------------------------------------------
    # 8. Conservative fallback
    # ------------------------------------------------------------------
    #
    # Unknown academic questions go to catalog RAG rather than being
    # automatically labeled OUT_OF_SCOPE. The RAG layer must still abstain if
    # it cannot retrieve supporting Towson evidence.
    return RouteDecision(
        intent=POLICY_INFORMATION,
        handler=HANDLER_CATALOG_RAG,
        confidence=0.55,
        reason=(
            "No specialized route matched. Send the question to grounded "
            "catalog retrieval and require abstention if evidence is missing."
        ),
        catalog_year=primary_catalog,
        comparison_catalog_year=comparison_catalog,
        course_codes=course_codes,
        track=track,
        transfer_institution=transfer_institution,
        student_specific=student_specific,
    )


# ---------------------------------------------------------------------------
# Frozen-dataset evaluation helper
# ---------------------------------------------------------------------------

def evaluate_router(dataset_path: str | Path) -> dict:
    """
    Compare deterministic router intents with TigerTrack's frozen test set.

    This evaluates intent routing only. It does not evaluate answer quality.
    """
    dataset_path = Path(dataset_path)

    with dataset_path.open("r", encoding="utf-8") as file:
        cases = json.load(file)

    results = []
    correct = 0

    for case in cases:
        expected = case.get("ground_truth", {}).get("expected_intent")
        question = case.get("question", "")

        decision = route_question(question)
        matched = decision.intent == expected

        if matched:
            correct += 1

        results.append(
            {
                "case_id": case.get("case_id"),
                "question": question,
                "expected_intent": expected,
                "predicted_intent": decision.intent,
                "handler": decision.handler,
                "matched": matched,
                "reason": decision.reason,
            }
        )

    total = len(results)

    return {
        "total_cases": total,
        "correct_intents": correct,
        "intent_accuracy": (correct / total) if total else 0.0,
        "mismatches": [
            result for result in results if not result["matched"]
        ],
        "results": results,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="TigerTrack deterministic intent router."
    )
    parser.add_argument(
        "question",
        nargs="?",
        help="Question to route.",
    )
    parser.add_argument(
        "--evaluate",
        type=Path,
        help=(
            "Evaluate router intents against a TigerTrack JSON dataset, e.g. "
            "evaluation/test_cases_frozen.json"
        ),
    )
    parser.add_argument(
        "--show-all",
        action="store_true",
        help="With --evaluate, include all case results instead of mismatches only.",
    )

    args = parser.parse_args()

    if args.evaluate:
        report = evaluate_router(args.evaluate)

        output = {
            "total_cases": report["total_cases"],
            "correct_intents": report["correct_intents"],
            "intent_accuracy": report["intent_accuracy"],
            "mismatches": report["mismatches"],
        }

        if args.show_all:
            output["results"] = report["results"]

        print(json.dumps(output, indent=2, ensure_ascii=False))
        return

    if not args.question:
        parser.error("Provide a question or use --evaluate.")

    decision = route_question(args.question)
    print(json.dumps(asdict(decision), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
