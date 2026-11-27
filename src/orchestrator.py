from __future__ import annotations

import argparse
import json
from typing import Any

from src.input_guard import check_input
from src.rag.academic_service import dispatch_catalog, ACADEMIC_INTENTS
from src.semantic_safety import LocalInputBlocked, safety_payload

from src.request_parser import (
    DEFAULT_PARSER_MODEL,
    PARSER_PROMPT_VERSION,
    TigerTrackRequest,
    parse_user_request,
)

from src.transfer.service import (
    evaluate_transfer_record,
    find_ccbc_options_for_towson_course,
    transfer_satisfies_requirement,
)

ADVISOR_REQUIRED = "ADVISOR_REQUIRED"
OUT_OF_SCOPE = "OUT_OF_SCOPE"
TRANSFER_EQUIVALENCY = "TRANSFER_EQUIVALENCY"
TRANSFER_REQUIREMENT_MATCH = "TRANSFER_REQUIREMENT_MATCH"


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
    "ACADEMIC_CONVERSATION": "academic_conversation",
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
    *, question: str = "",
) -> dict[str, Any]:
    """Dispatch a validated TigerTrackRequest to the appropriate subsystem."""
    # safety_status is computed by Python from the five validated flags.
    if request.safety_status != "CLEAR":
        status = "SAFETY_UNCERTAIN" if request.safety_status == "UNCERTAIN" else request.safety_status
        output = safety_payload(status, "semantic_safety")
        # Only booleans, not original input or extracted academic fields.
        output["route"]["safety_flags"] = request.safety_flags.model_dump()
        return output

    handler = INTENT_TO_HANDLER[request.intent]

    # Preserve explicit OUT_OF_SCOPE (e.g. professor recommendations), but
    # never dispatch tools when a request asks for a personalized decision.
    if request.intent == ADVISOR_REQUIRED or (
        request.asks_for_recommendation and request.intent != OUT_OF_SCOPE
    ):
        route = _structured_route_payload(request)
        route.update(intent=ADVISOR_REQUIRED, handler="advisor_redirect")
        return {
            "route": route,
            "result": {
                "status": ADVISOR_REQUIRED,
                "message": (
                    "Academic decisions can be difficult, and it makes sense to want "
                    "help understanding your options. I can explain published academic "
                    "requirements, but I can’t decide which option is right for you. "
                    "I’d recommend talking with your assigned academic advisor or "
                    "advising department so you can discuss your circumstances and "
                    "how each option might affect your academic progress. If you’d "
                    "like, I can also help you look up relevant course requirements."
                ),
            },
        }

    if request.intent == "ACADEMIC_CONVERSATION":
        return {"route": _structured_route_payload(request), "result": {"status": "ACADEMIC_CONVERSATION", "message": "I’m here to help you understand academic information, one question at a time."}}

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
            "academic retrieval or transfer service can evaluate this request safely.",
        )

    if handler == "transfer":
        return _dispatch_structured_transfer(request)

    if request.intent in ACADEMIC_INTENTS:
        route = _structured_route_payload(request)
        route["handler"] = "catalog_rag"
        return {"route": route, "result": dispatch_catalog(request, question)}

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
    """Fail closed: no alternate routing, raw input, or academic generation."""
    return safety_payload("SAFETY_UNAVAILABLE", "safety_unavailable")


def dispatch_question(
    question: str,
    parser_model: str = DEFAULT_PARSER_MODEL,
    allow_fallback: bool = True,
    *, context=None, generate_title=False, on_safety_clear=None,
) -> dict[str, Any]:
    """
    End-to-end TigerTrack request orchestration.

    1. Gemini converts messy natural language into TigerTrackRequest JSON.
    2. Pydantic validates and normalizes the request.
    3. Python dispatches validated fields to deterministic tools.
    4. If parsing fails, return a fixed local safety-unavailable response.
    """
    decision = check_input(question)
    if not decision.allowed:
        return safety_payload(decision.status, "local_guard")

    try:
        request = parse_user_request(
            question=question,
            model_name=parser_model,
            **({"context": context} if context is not None else {}),
            **({"generate_title": True} if generate_title else {}),
        )
    except LocalInputBlocked as error:
        return safety_payload(error.decision.status, "local_guard")
    except Exception as error:
        if not allow_fallback:
            raise RuntimeError("TigerTrack safety assessment unavailable.") from None
        return _deterministic_fallback(question, error)

    if request.safety_status == "CLEAR" and on_safety_clear is not None:
        on_safety_clear()
    output = _dispatch_structured(request, question=question)
    if request.safety_status != "CLEAR":
        return output
    output["parser"] = {
        "mode": "gemini_structured",
        "model": parser_model,
        "schema": "TigerTrackRequest",
        "prompt_version": PARSER_PROMPT_VERSION,
        "parsed_intent": request.intent,
        "parsed_needs_clarification": request._parsed_needs_clarification,
        "context_forwarded_to_parser": request._context_forwarded,
        "context_validation_passed": request._context_validation_passed,
    }
    if generate_title:
        output["parser"]["title_prompt_version"] = "conversation-title-v1"
        # Display-only metadata: never inserted into the structured route.
        from src.memory.titles import safe_generated_title
        output["conversation_title"] = safe_generated_title(
            getattr(request, "conversation_title", None), question)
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
        help="Raise a generic safe error instead of returning the local fallback.",
    )

    args = parser.parse_args()

    if args.parse_only:
        try:
            request = parse_user_request(question=args.question, model_name=args.model)
        except LocalInputBlocked as error:
            print(json.dumps(safety_payload(error.decision.status, "local_guard"), indent=2))
            return
        except Exception:
            print(json.dumps(safety_payload("SAFETY_UNAVAILABLE", "safety_unavailable"), indent=2))
            return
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
