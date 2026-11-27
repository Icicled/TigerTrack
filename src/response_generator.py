from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai

from src.request_parser import DEFAULT_PARSER_MODEL
from src.input_guard import check_input
from src.response_examples import build_style_instruction
from src.response_constraints import OPERATING_CONSTRAINTS
from src.semantic_safety import FIXED_BOUNDARY_STATUSES, CONVERSATIONAL_BOUNDARY_STATUSES, LocalInputBlocked

from src.prompt_loader import load_prompt
from src.evidence_citations import RAG_ANSWER_STATUSES, prepare_catalog_evidence


BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DEFAULT_RESPONSE_MODEL = "gemini-3.5-flash-lite"


RESPONSE_SYSTEM_INSTRUCTION = load_prompt("enhanced/response_generation.txt")


class EmptyResponse(ValueError):
    """No usable text was returned by the generator."""


def _build_client() -> genai.Client:
    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise ValueError(
            "GEMINI_API_KEY was not found. Make sure it exists in .env."
        )

    return genai.Client(api_key=api_key)


def generate_grounded_response(
    question: str,
    payload: dict[str, Any],
    model_name: str = DEFAULT_RESPONSE_MODEL,
    *, recent_messages=None,
) -> str:
    """
    Generate a natural-language answer from TigerTrack's grounded result.

    This call interprets retrieved catalog evidence; transfer results remain structured.
    """
    decision = check_input(question)
    if not decision.allowed:
        raise LocalInputBlocked(decision)
    route = payload.get("route", {})
    result = payload.get("result", {})
    status = result.get("status") if isinstance(result, dict) else None
    if route.get("safety_status") != "CLEAR" or status in FIXED_BOUNDARY_STATUSES:
        raise ValueError("Grounded generation requires a clear, non-terminal request.")

    model_result = prepare_catalog_evidence(result)[0] if status in RAG_ANSWER_STATUSES else result
    grounded_input = {
        "original_question": question,
        "structured_request": route,
        "grounded_result": model_result,
    }

    # Only boundary replies use bounded previous user text. Previously saved
    # assistant text is not re-sent, and the parser/academic tools never see this.
    if status in CONVERSATIONAL_BOUNDARY_STATUSES and recent_messages:
        prior = [m["content"] for m in recent_messages[-4:]
                 if isinstance(m, dict) and m.get("role") == "user"
                 and check_input(m.get("content")).allowed
                 and len(m["content"]) <= 600][-2:]
        if prior:
            grounded_input["recent_user_questions"] = prior

    client = _build_client()

    interaction = client.interactions.create(
        model=model_name,
        system_instruction=(OPERATING_CONSTRAINTS + "\n\n" +
                            RESPONSE_SYSTEM_INSTRUCTION + "\n\n" +
                            build_style_instruction(route, result)),
        input=json.dumps(
            grounded_input,
            ensure_ascii=False,
            indent=2,
        ),
        store=False,
    )

    text = getattr(interaction, "output_text", None)
    if not isinstance(text, str) or not text.strip():
        raise EmptyResponse("No usable generated text.")
    return text.strip()


def get_response_model_metadata(
    parser_model: str = DEFAULT_PARSER_MODEL,
    response_model: str = DEFAULT_RESPONSE_MODEL,
) -> dict[str, str]:
    return {
        "parser_model": parser_model,
        "response_model": response_model,
    }
