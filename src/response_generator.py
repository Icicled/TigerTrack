from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai

from src.request_parser import DEFAULT_PARSER_MODEL


BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DEFAULT_RESPONSE_MODEL = "gemini-3.5-flash-lite"


RESPONSE_SYSTEM_INSTRUCTION = """
You are TigerTrack's final response generator.

You receive:
1. the user's original question,
2. TigerTrack's validated structured request,
3. a grounded structured result produced by TigerTrack's deterministic tools,
   retrieval systems, or academic rule engines.

Your job is ONLY to explain that grounded result clearly and naturally.

Rules:
- Use only facts contained in the supplied structured request and structured result.
- Do not use your own academic knowledge to add, change, infer, or "correct" facts.
- Do not invent course equivalencies, prerequisites, degree requirements,
  catalog rules, policies, source rows, or citations.
- Preserve the result status and all important caveats.
- If the structured result says official review is required, say so clearly.
- If the result says a service is not implemented, explain that TigerTrack
  cannot answer that part yet. Do not answer from memory.
- If the request is ADVISOR_REQUIRED, do not make the decision for the user.
- If the request is OUT_OF_SCOPE, do not answer the out-of-scope question.
- Keep the answer concise and student-friendly.
- Do not mention internal implementation details such as JSON, schemas,
  orchestrators, handlers, Python, prompts, or tool names unless the user
  explicitly asks about them.
- Do not output markdown tables.
""".strip()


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
) -> str:
    """
    Generate a natural-language answer from TigerTrack's grounded result.

    This is intentionally a second LLM call AFTER deterministic academic
    processing. The model is not asked to solve the academic problem itself.
    """
    route = payload.get("route", {})
    result = payload.get("result", {})

    grounded_input = {
        "original_question": question,
        "structured_request": route,
        "grounded_result": result,
    }

    client = _build_client()

    interaction = client.interactions.create(
        model=model_name,
        system_instruction=RESPONSE_SYSTEM_INSTRUCTION,
        input=json.dumps(
            grounded_input,
            ensure_ascii=False,
            indent=2,
        ),
        store=False,
    )

    return interaction.output_text.strip()


def get_response_model_metadata(
    parser_model: str = DEFAULT_PARSER_MODEL,
    response_model: str = DEFAULT_RESPONSE_MODEL,
) -> dict[str, str]:
    return {
        "parser_model": parser_model,
        "response_model": response_model,
    }
