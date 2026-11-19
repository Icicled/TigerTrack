from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from typing import Any

from src.request_parser import (
    DEFAULT_PARSER_MODEL,
    TigerTrackRequest,
    parse_user_request,
)
from src.router import (
    ADVISOR_REQUIRED,
    OUT_OF_SCOPE,
    TRANSFER_EQUIVALENCY,
    TRANSFER_REQUIREMENT_MATCH,
    route_question,
)
from src.transfer.service import (
    evaluate_transfer_record,
    find_ccbc_options_for_towson_course,
    transfer_satisfies_requirement,
)


NOT_IMPLEMENTED = "NOT_IMPLEMENTED"
INSUFFICIENT_INFORMATION = "INSUFFICIENT_INFORMATION"


INTENT_TO_HANDLER = {
    "PREREQUISITE_LOOKUP": "prerequisite",
    "PREREQUISITE_ELIGIBILITY": "prerequisite",
    "DEGREE_REQUIREMENT_STATUS": "degree_status",
    "TRANSFER_EQUIVALENCY": "transfer",
    "TRANSFER_REQUIREMENT_MATCH": "transfer",
    "POLICY_INFORMATION": "policy",
    "ADVISOR_REQUIRED": "advisor_redirect",
    "OUT_OF_SCOPE": "out_of_scope",
}


def _structured_route_payload(request: TigerTrackRequest) -> dict[str, Any]:
    """Return parser output plus the handler derived from its validated intent."""
    payload = request.model_dump()
    payload["handler"] = INTENT_TO_HANDLER[request.intent]
    return payload


def _missing_result(
    request: TigerTrackRequest,
    message: str,
) -> dict[str, Any]:
    return {
        "route": _structured_route_payload(request),
        "result": {
            "status": INSUFFICIENT_INFORMATION,
            "message": message,
            "missing_information": request.missing_information,
        },
    }


def _dispatch_structured_transfer(
    request: TigerTrackRequest,
) -> dict[str, Any]:
    """Dispatch a validated structured transfer request without NLP regex."""
    route_payload = _structured_route_payload(request)

    source_courses = request.source_courses or request.transfer_courses
    target_courses = request.target_courses

    if request.intent == TRANSFER_REQUIREMENT_MATCH:
        if not source_courses or not target_courses:
            return _missing_result(
                request,
                "TigerTrack needs both the CCBC source course(s) and the "
                "Towson target course requirement to evaluate this request.",
            )

        checks = [
            transfer_satisfies_requirement(source_courses, target)
            for target in target_courses
        ]

        return {
            "route": route_payload,
            "result": (
                checks[0]
                if len(checks) == 1
                else {
                    "status": "MULTIPLE_REQUIREMENT_RESULTS",
                    "checks": checks,
                }
            ),
        }

    if request.intent != TRANSFER_EQUIVALENCY:
        raise ValueError(
            f"Unsupported structured transfer intent: {request.intent}"
        )

    if request.transfer_direction == "TOWSON_TO_CCBC":
        if not target_courses:
            return _missing_result(
                request,
                "TigerTrack could not identify the Towson course whose CCBC "
                "equivalencies are being requested.",
            )

        results = [
            find_ccbc_options_for_towson_course(target)
            for target in target_courses
        ]

        return {
            "route": route_payload,
            "result": results[0] if len(results) == 1 else results,
        }

    if request.transfer_direction == "CCBC_TO_TOWSON":
        if not source_courses:
            return _missing_result(
                request,
                "TigerTrack could not identify the CCBC source course(s).",
            )

        return {
            "route": route_payload,
            "result": evaluate_transfer_record(source_courses),
        }

    if request.transfer_direction == "COMPARE":
        if not source_courses or not target_courses:
            return _missing_result(
                request,
                "TigerTrack needs both the CCBC source course(s) and Towson "
                "target course(s) for an equivalency comparison.",
            )

        transfer_record = evaluate_transfer_record(source_courses)

        exact_equivalents: set[str] = set()
        elective_equivalents: set[str] = set()

        for mapping in transfer_record["mappings"]:
            if mapping["status"] == "EQUIVALENT_FOUND":
                exact_equivalents.update(mapping["towson_courses"])
            elif mapping["status"] == "ELECTIVE_CREDIT":
                elective_equivalents.update(mapping["towson_courses"])

        comparisons = [
            {
                "target_towson_course": target,
                "matches_requested_target": target in exact_equivalents,
            }
            for target in target_courses
        ]

        return {
            "route": route_payload,
            "result": {
                "status": transfer_record["status"],
                "comparisons": comparisons,
                "exact_equivalents_found": sorted(exact_equivalents),
                "elective_equivalents_found": sorted(elective_equivalents),
                "transfer_record": transfer_record,
            },
        }

    return _missing_result(
        request,
        "TigerTrack identified a transfer question but could not determine "
        "the transfer direction safely.",
    )


def _dispatch_structured(
    request: TigerTrackRequest,
) -> dict[str, Any]:
    """Dispatch a validated TigerTrackRequest to the appropriate subsystem."""
    handler = INTENT_TO_HANDLER[request.intent]

    if handler == "transfer":
        return _dispatch_structured_transfer(request)

    if request.intent == ADVISOR_REQUIRED:
        return {
            "route": _structured_route_payload(request),
            "result": {
                "status": ADVISOR_REQUIRED,
                "message": (
                    "TigerTrack can provide factual academic information, but "
                    "it cannot make personalized advising decisions. Please "
                    "contact your assigned academic advisor or advising "
                    "department for this question."
                ),
            },
        }

    if request.intent == OUT_OF_SCOPE:
        return {
            "route": _structured_route_payload(request),
            "result": {
                "status": OUT_OF_SCOPE,
                "message": "This request is outside TigerTrack's supported scope.",
            },
        }

    if request.needs_clarification:
        return _missing_result(
            request,
            "TigerTrack needs additional information before the selected "
            "deterministic subsystem can evaluate this request safely.",
        )

    return {
        "route": _structured_route_payload(request),
        "result": {
            "status": NOT_IMPLEMENTED,
            "handler": handler,
            "message": (
                f"The '{handler}' subsystem has not been connected to the "
                "orchestrator yet."
            ),
        },
    }


def _deterministic_fallback(question: str, error: Exception) -> dict[str, Any]:
    """
    Fall back to the regex router if the structured parser/API is unavailable.

    This fallback preserves availability, but it does not attempt to recreate
    every semantic field produced by the Gemini parser.
    """
    route = route_question(question)

    return {
        "route": asdict(route),
        "result": {
            "status": NOT_IMPLEMENTED,
            "handler": route.handler,
            "message": (
                "The structured parser was unavailable, so TigerTrack fell "
                "back to the deterministic router. Semantic tool arguments "
                "were not executed automatically."
            ),
        },
        "parser": {
            "mode": "deterministic_fallback",
            "error_type": type(error).__name__,
        },
    }


def dispatch_question(
    question: str,
    parser_model: str = DEFAULT_PARSER_MODEL,
    allow_fallback: bool = True,
) -> dict[str, Any]:
    """
    End-to-end TigerTrack request orchestration.

    1. Gemini converts messy natural language into TigerTrackRequest JSON.
    2. Pydantic validates and normalizes the request.
    3. Python dispatches validated fields to deterministic tools.
    4. If parsing fails, the legacy deterministic router may be used as a
       non-executing fallback.
    """
    try:
        request = parse_user_request(
            question=question,
            model_name=parser_model,
        )
    except Exception as error:
        if not allow_fallback:
            raise
        return _deterministic_fallback(question, error)

    output = _dispatch_structured(request)
    output["parser"] = {
        "mode": "gemini_structured",
        "model": parser_model,
        "schema": "TigerTrackRequest",
    }
    return output


def main() -> None:
    parser = argparse.ArgumentParser(
        description="TigerTrack enhanced-system orchestrator."
    )
    parser.add_argument(
        "question",
        help="Natural-language question to parse, route, and dispatch.",
    )
    parser.add_argument(
        "--model",
        default=DEFAULT_PARSER_MODEL,
        help=f"Structured-parser Gemini model (default: {DEFAULT_PARSER_MODEL})",
    )
    parser.add_argument(
        "--parse-only",
        action="store_true",
        help="Show the validated structured request without dispatching a tool.",
    )
    parser.add_argument(
        "--no-fallback",
        action="store_true",
        help="Raise parser/API errors instead of using the deterministic fallback.",
    )

    args = parser.parse_args()

    if args.parse_only:
        request = parse_user_request(
            question=args.question,
            model_name=args.model,
        )
        print(json.dumps(request.model_dump(), indent=2, ensure_ascii=False))
        return

    result = dispatch_question(
        question=args.question,
        parser_model=args.model,
        allow_fallback=not args.no_fallback,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
