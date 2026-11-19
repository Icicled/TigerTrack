from __future__ import annotations

from typing import Any

from src.enhanced import (
    ask_enhanced as ask_enhanced_deterministic,
    build_user_summary,
    collect_transfer_evidence,
)
from src.request_parser import DEFAULT_PARSER_MODEL
from src.response_generator import (
    DEFAULT_RESPONSE_MODEL,
    generate_grounded_response,
)


def ask_fully_enhanced(
    question: str,
    parser_model: str = DEFAULT_PARSER_MODEL,
    response_model: str = DEFAULT_RESPONSE_MODEL,
) -> dict[str, Any]:
    """
    Run the full TigerTrack enhanced pipeline:

    user question
      -> Gemini structured parser
      -> validated request
      -> Python orchestrator
      -> deterministic grounded service
      -> Gemini grounded response generator

    If the final Gemini response call fails, TigerTrack keeps the grounded
    result and falls back to the deterministic formatter.
    """
    payload = ask_enhanced_deterministic(
        question=question,
        parser_model=parser_model,
    )

    try:
        final_answer = generate_grounded_response(
            question=question,
            payload=payload,
            model_name=response_model,
        )

        response_meta = {
            "mode": "gemini_grounded_response",
            "model": response_model,
            "fallback_used": False,
        }

    except Exception as error:
        final_answer = build_user_summary(payload)

        response_meta = {
            "mode": "deterministic_fallback",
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
