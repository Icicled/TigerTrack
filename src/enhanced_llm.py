from __future__ import annotations

from typing import Any

from src.enhanced import (
    ask_enhanced as ask_enhanced_deterministic,
    build_user_summary,
    collect_transfer_evidence,
)
from src.request_parser import DEFAULT_PARSER_MODEL
from src.output_guard import validate_output
from src.semantic_safety import FIXED_BOUNDARY_STATUSES, CONVERSATIONAL_BOUNDARY_STATUSES, safety_payload
from src.response_generator import (
    DEFAULT_RESPONSE_MODEL,
    generate_grounded_response,
)


def ask_fully_enhanced(
    question: str,
    parser_model: str = DEFAULT_PARSER_MODEL,
    response_model: str = DEFAULT_RESPONSE_MODEL,
    *, context=None, recent_messages=None,
) -> dict[str, Any]:
    """
    Run the full TigerTrack enhanced pipeline:

    user question
      -> Gemini structured parser
      -> validated request
      -> Python orchestrator
      -> catalog retrieval or structured transfer service
      -> Gemini grounded response generator

    If the final Gemini response call fails, TigerTrack keeps the grounded
    result and falls back to an evidence-unavailable explanation for RAG, or the transfer formatter.
    """
    payload = ask_enhanced_deterministic(
        question=question,
        parser_model=parser_model,
        **({"context": context} if context is not None else {}),
    )

    result = payload.get("result", {})
    status = result.get("status") if isinstance(result, dict) else None
    if status in FIXED_BOUNDARY_STATUSES:
        return {**payload, "final_answer": build_user_summary(payload),
                "response_generator": {"mode": "fixed_local_response", "fallback_used": False}}
    if payload.get("route", {}).get("safety_status") != "CLEAR":
        payload = safety_payload("SAFETY_UNAVAILABLE", "safety_unavailable")
        return {**payload, "final_answer": build_user_summary(payload),
                "response_generator": {"mode": "fixed_local_response", "fallback_used": False}}

    if status in {"RAG_NO_EVIDENCE", "RAG_UNAVAILABLE"}:
        return {**payload, "final_answer": build_user_summary(payload),
                "response_generator": {"mode": "evidence_unavailable", "fallback_used": False}}

    try:
        final_answer = generate_grounded_response(
            question=question,
            payload=payload,
            model_name=response_model,
            **({"recent_messages": recent_messages} if recent_messages and status in CONVERSATIONAL_BOUNDARY_STATUSES else {}),
        )

        if not isinstance(final_answer, str) or not final_answer.strip():
            raise ValueError("Empty grounded response")
        final_answer = final_answer.strip()

        validation = validate_output(final_answer, result)
        if not validation.allowed:
            return {
                **payload,
                "final_answer": build_user_summary(payload),
                "response_generator": {
                    "mode": "retrieval_only_fallback" if status in {"RAG_EVIDENCE_RETRIEVED", "RAG_PARTIAL_EVIDENCE"} else "deterministic_fallback",
                    "model": response_model,
                    "fallback_used": True,
                    "error_type": "OutputValidationRejected",
                    "output_validation": list(validation.violations),
                },
            }

        response_meta = {
            "mode": "gemini_grounded_response",
            "model": response_model,
            "fallback_used": False,
        }

    except Exception as error:
        final_answer = build_user_summary(payload)

        response_meta = {
            "mode": "retrieval_only_fallback" if status in {"RAG_EVIDENCE_RETRIEVED", "RAG_PARTIAL_EVIDENCE"} else "deterministic_fallback",
            "model": response_model,
            "fallback_used": True,
            "error_type": type(error).__name__,
        }

    return {
        **payload,
        "final_answer": final_answer,
        "response_generator": response_meta,
    }


def get_evidence(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Expose transfer evidence for the fully enhanced UI."""
    return collect_transfer_evidence(payload)
