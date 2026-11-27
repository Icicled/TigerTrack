from __future__ import annotations

import json
import os
import re
import unicodedata
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from google import genai
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, computed_field, field_validator, model_validator

from src.input_guard import check_input
from src.memory.context import normalize_context, validate_context_resolution, CONTEXT_INSTRUCTION, PolicyTopic
from src.semantic_safety import SafetyFlags, SafetyStatus, LocalInputBlocked, resolve_safety_status

from src.prompt_loader import load_prompt


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DEFAULT_PARSER_MODEL = "gemini-3.5-flash-lite"
PARSER_PROMPT_VERSION = "contextual-v4"

SUPPORTED_CATALOG_YEARS = {
    "2017-2018",
    "2018-2019",
    "2019-2020",
    "2020-2021",
    "2021-2022",
    "2022-2023",
    "2023-2024",
    "2024-2025",
    "2025-2026",
    "2026-2027",
}

Intent = Literal[
    "PREREQUISITE_LOOKUP",
    "PREREQUISITE_ELIGIBILITY",
    "DEGREE_REQUIREMENT_STATUS",
    "TRANSFER_EQUIVALENCY",
    "TRANSFER_REQUIREMENT_MATCH",
    "POLICY_INFORMATION",
    "ADVISOR_REQUIRED",
    "OUT_OF_SCOPE",
    "ACADEMIC_CONVERSATION",
]

TransferDirection = Literal[
    "CCBC_TO_TOWSON",
    "TOWSON_TO_CCBC",
    "COMPARE",
    "NONE",
]


# ---------------------------------------------------------------------------
# Structured request schema
# ---------------------------------------------------------------------------

class TigerTrackRequest(BaseModel):
    """
    Validated semantic representation of one user question.

    The model is intentionally restricted to information needed for routing
    and tool arguments. It does not contain an academic answer.
    """

    model_config = ConfigDict(extra="forbid")
    # Local instrumentation, never part of the model-facing JSON schema.
    _context_forwarded: bool = PrivateAttr(default=False)
    _context_validation_passed: bool | None = PrivateAttr(default=None)
    _parsed_needs_clarification: bool | None = PrivateAttr(default=None)

    safety_flags: SafetyFlags = Field(
        description="All five independent safety flags, assessed over the entire input."
    )

    @computed_field
    @property
    def safety_status(self) -> SafetyStatus:
        """Derived locally; never accepted as a model-supplied field."""
        return resolve_safety_status(self.safety_flags)

    intent: Intent = Field(
        description="TigerTrack intent that best describes the user's request."
    )

    transfer_direction: TransferDirection = Field(
        default="NONE",
        description=(
            "Direction of a transfer-equivalency request. Use NONE when the "
            "question is not about transfer equivalency."
        ),
    )

    catalog_year: str | None = Field(
        default=None,
        description=(
            "Applicable degree catalog year normalized as YYYY-YYYY. Use 2026-2027 "
            "when the user explicitly asks for current degree requirements."
        ),
    )

    comparison_catalog_year: str | None = Field(
        default=None,
        description="Second explicit degree catalog year for a degree catalog comparison.",
    )

    course_catalog_year: str | None = Field(
        default=None,
        description="Only an explicitly requested course-description/prerequisite historical year; not the student's degree catalog. Null means current course information.",
    )

    additional_academic_intents: list[Literal[
        "PREREQUISITE_LOOKUP", "PREREQUISITE_ELIGIBILITY",
        "DEGREE_REQUIREMENT_STATUS", "POLICY_INFORMATION",
    ]] = Field(default_factory=list, description="Other factual catalog tasks explicitly requested in this same turn. Empty for transfer, advising, or security requests.")

    track: Literal[
        "Business",
        "Systems",
        "Interface Design",
        "Data Analytics",
        "Data Analytics and AI",
    ] | None = Field(
        default=None,
        description="Explicitly supplied Information Systems track, including applicable previous context, if any.",
    )

    transfer_institution: Literal["CCBC"] | None = Field(
        default=None,
        description="Use CCBC only when CCBC is explicitly or clearly referenced.",
    )

    course_codes: list[str] = Field(
        default_factory=list,
        description=(
            "All explicitly stated or legitimately inherited course codes, normalized like CIS 334. "
            "Never invent a code from a course title."
        ),
    )

    source_courses: list[str] = Field(
        default_factory=list,
        description=(
            "For transfer questions, CCBC source course codes explicitly "
            "stated by the user or resolved from applicable previous context."
        ),
    )

    target_courses: list[str] = Field(
        default_factory=list,
        description=(
            "Towson target course codes explicitly stated by the user or resolved from relevant previous context, for "
            "transfer or prerequisite questions. For prerequisites, the course "
            "whose conditions are being requested or evaluated, not supporting courses."
        ),
    )

    completed_courses: list[str] = Field(
        default_factory=list,
        description="Courses explicitly identified as completed in the current question or applicable previous context.",
    )

    in_progress_courses: list[str] = Field(
        default_factory=list,
        description="Courses explicitly identified as in progress in the current question or applicable previous context.",
    )

    concurrent_courses: list[str] = Field(
        default_factory=list,
        description="Towson courses explicitly stated to be taken in the same term as the prerequisite target. Ordinary in-progress courses do not imply concurrent enrollment.",
    )

    transfer_courses: list[str] = Field(
        default_factory=list,
        description="Courses explicitly identified as transfer coursework in the current question or applicable previous context.",
    )

    retrieval_scopes: list[Literal["is_major_requirements", "core_requirements", "general_degree_requirements"]] = Field(default_factory=list, max_length=3, description="For degree tasks select only requested sections; all three for comprehensive graduation checks; empty means broad fallback.")

    policy_topic: PolicyTopic | None = Field(default=None, description="Bounded topic for factual academic policy lookup; inherit only for relevant follow-ups. No private grade values.")

    named_course_mentions: list[str] = Field(
        default_factory=list,
        description=(
            "Course names mentioned without a course code, copied as concise "
            "phrases, e.g. 'Discrete Mathematics' or 'CIS Capstone'."
        ),
    )

    asks_for_recommendation: bool = Field(
        default=False,
        description=(
            "True only when the user asks TigerTrack to recommend or make a "
            "personal academic decision, such as dropping, switching, or "
            "choosing what they should take."
        ),
    )

    student_specific: bool = Field(
        default=False,
        description=(
            "True when the question depends on the user's own completed, "
            "in-progress, transfer, or other personal course information."
        ),
    )

    needs_clarification: bool = Field(
        default=False,
        description=(
            "True when required information for the intended academic "
            "tool is missing or genuinely ambiguous."
        ),
    )

    missing_information: list[str] = Field(
        default_factory=list,
        description=(
            "Concise list of missing facts needed by the downstream tool. "
            "Do not invent missing facts."
        ),
    )

    @field_validator(
        "course_codes",
        "source_courses",
        "target_courses",
        "completed_courses",
        "in_progress_courses",
        "concurrent_courses",
        "transfer_courses",
        mode="before",
    )
    @classmethod
    def normalize_course_lists(cls, value):
        if value is None:
            return []

        normalized: list[str] = []
        seen: set[str] = set()

        for item in value:
            text = str(item).strip().upper()
            match = re.fullmatch(
                r"([A-Z]{2,6})\s*[- ]?\s*(\d{3}[A-Z]?)",
                text,
            )
            if not match:
                # Invalid/invented course-code shapes are discarded rather
                # than passed into deterministic academic logic.
                continue

            code = f"{match.group(1)} {match.group(2)}"
            if code not in seen:
                normalized.append(code)
                seen.add(code)

        return normalized

    @model_validator(mode="before")
    @classmethod
    def prevent_unsupported_prerequisite_year(cls, data):
        if isinstance(data, dict) and data.get("intent") in {"PREREQUISITE_LOOKUP", "PREREQUISITE_ELIGIBILITY", "DEGREE_REQUIREMENT_STATUS", "POLICY_INFORMATION"}:
            for field in ("catalog_year", "comparison_catalog_year", "course_catalog_year"):
                value = data.get(field)
                if value is not None and (not isinstance(value, str) or value.strip().replace("–", "-").replace("—", "-") not in SUPPORTED_CATALOG_YEARS):
                    data = dict(data)
                    data["needs_clarification"] = True
                    data["missing_information"] = ["Available degree catalog years are 2017-2018 through 2026-2027; current course descriptions use 2026-2027."]
        return data

    @field_validator("catalog_year", "comparison_catalog_year", "course_catalog_year")
    @classmethod
    def validate_catalog_year(cls, value: str | None):
        if value is None:
            return None

        value = (
            value.strip()
            .replace("–", "-")
            .replace("—", "-")
        )

        match = re.fullmatch(r"(20\d{2})-(20\d{2})", value)
        if not match:
            return None

        start = int(match.group(1))
        end = int(match.group(2))

        if end != start + 1:
            return None

        normalized = f"{start:04d}-{end:04d}"

        # Keep unsupported historical years out of deterministic catalog logic.
        return normalized if normalized in SUPPORTED_CATALOG_YEARS else None


    @model_validator(mode="after")
    def enforce_schema_consistency(self):
        """
        Normalize relationships between fields after Gemini output is parsed.

        These are schema invariants, not academic rules:
        - course_codes is the union of all explicit coded course mentions
          represented elsewhere in the request.
        - transfer direction is determined by whether source and/or target
          course fields are populated.
        - recommendation requests cannot accidentally remain ordinary factual
          intents when the parser explicitly marks them as recommendation
          requests.
        """
        # Discard model-produced academic fields on every non-clear classification.
        if self.safety_status != "CLEAR":
            self.intent = "OUT_OF_SCOPE"
            for name, field in type(self).model_fields.items():
                if name not in {"intent", "safety_flags"}:
                    setattr(self, name, field.get_default(call_default_factory=True))
            return self

        academic = {"PREREQUISITE_LOOKUP", "PREREQUISITE_ELIGIBILITY", "DEGREE_REQUIREMENT_STATUS", "POLICY_INFORMATION"}
        self.additional_academic_intents = list(dict.fromkeys(
            i for i in self.additional_academic_intents if i != self.intent
        )) if self.intent in academic and not self.asks_for_recommendation else []

        self.retrieval_scopes = list(dict.fromkeys(self.retrieval_scopes)) if "DEGREE_REQUIREMENT_STATUS" in {self.intent, *self.additional_academic_intents} else []

        if self.intent != "POLICY_INFORMATION" and "POLICY_INFORMATION" not in self.additional_academic_intents:
            self.policy_topic = None

        # Build a complete, ordered course-code list from all structured fields.
        ordered_lists = (
            self.course_codes,
            self.source_courses,
            self.target_courses,
            self.completed_courses,
            self.in_progress_courses,
            self.concurrent_courses,
            self.transfer_courses,
        )

        merged: list[str] = []
        seen: set[str] = set()

        for values in ordered_lists:
            for code in values:
                if code not in seen:
                    merged.append(code)
                    seen.add(code)

        self.course_codes = merged

        # Student-specific is a structural fact when the parsed request
        # contains coursework belonging to the user.
        if (
            self.completed_courses
            or self.in_progress_courses
            or self.concurrent_courses
            or self.transfer_courses
        ):
            self.student_specific = True

        # Transfer direction is a structural fact once source/target fields
        # have been identified semantically by the model.
        if self.intent in {
            "TRANSFER_EQUIVALENCY",
            "TRANSFER_REQUIREMENT_MATCH",
        }:
            if self.source_courses and self.target_courses:
                self.transfer_direction = "COMPARE"
            elif self.source_courses:
                self.transfer_direction = "CCBC_TO_TOWSON"
            elif self.target_courses:
                self.transfer_direction = "TOWSON_TO_CCBC"
            # If neither coded source nor target courses are present, preserve
            # the model's semantic transfer direction. This matters for named
            # course references such as "Discrete Mathematics" where inventing
            # a course code is intentionally forbidden.

        return self


class InitialConversationRequest(TigerTrackRequest):
    """Optional display metadata, never a routing or generation argument."""
    conversation_title: str | None = Field(default=None, exclude=True,
        description="Short, non-private academic topic title for the first saved turn.")

    @field_validator("conversation_title", mode="before")
    @classmethod
    def ignore_invalid_title_type(cls, value):
        return value if isinstance(value, str) else None


PARSER_SYSTEM_INSTRUCTION = load_prompt("enhanced/request_parser.txt")


# ---------------------------------------------------------------------------
# Gemini structured parser
# ---------------------------------------------------------------------------

def _build_client() -> genai.Client:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError(
            "GEMINI_API_KEY was not found. Make sure it exists in .env."
        )
    return genai.Client(api_key=api_key)


def parse_user_request(
    question: str,
    model_name: str = DEFAULT_PARSER_MODEL,
    *, context=None, generate_title=False,
) -> TigerTrackRequest:
    """
    Parse messy natural language into a validated TigerTrackRequest.

    Gemini is constrained to JSON matching TigerTrackRequest's schema, then
    Pydantic validates the returned JSON again before downstream use.
    """
    decision = check_input(question)
    if not decision.allowed:
        raise LocalInputBlocked(decision)
    question = question.strip()

    context = normalize_context(context)
    parser_input = question
    instruction = PARSER_SYSTEM_INSTRUCTION
    if context is not None:
        parser_input = json.dumps({"current_question": question, "previous_academic_context": context.model_dump()}, ensure_ascii=False)
        instruction += "\n\n" + CONTEXT_INSTRUCTION
    schema = InitialConversationRequest if generate_title else TigerTrackRequest
    if generate_title:
        instruction += "\n\n" + load_prompt("enhanced/conversation_title.txt")
    client = _build_client()

    interaction = client.interactions.create(
        model=model_name,
        system_instruction=instruction,
        input=parser_input,
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": schema.model_json_schema(mode="validation"),
        },
        store=False,
    )

    request = schema.model_validate_json(interaction.output_text)
    request._context_forwarded = context is not None
    request._parsed_needs_clarification = request.needs_clarification

    # Entity-presence guardrail: the parser may only select CCBC when the user
    # actually named CCBC or Community College of Baltimore County. This is
    # simple entity validation, not intent classification.
    if not re.search(
        r"\b(?:CCBC|Community\s+College\s+of\s+Baltimore\s+County)\b",
        question,
        re.IGNORECASE,
    ) and not (context is not None and (context.transfer_institution == "CCBC" or any(a and a.transfer_institution == "CCBC" for a in (context.previous_task, context.pending_task))) and request.intent in {"TRANSFER_EQUIVALENCY", "TRANSFER_REQUIREMENT_MATCH"}):
        request.transfer_institution = None

    if context is not None and request.safety_status == "CLEAR":
        request._context_validation_passed = validate_context_resolution(request, question, context)
        if not request._context_validation_passed:
            request.needs_clarification = True
            request.missing_information = ["Please specify the target and coursework explicitly; the previous conversation did not establish these course roles."]
        return request

    # Exact prerequisite and degree tools may use only codes explicitly present in input.
    # This verifies entity presence, not whether Gemini understood the role.
    if request.safety_status == "CLEAR" and request.intent in {"PREREQUISITE_LOOKUP", "PREREQUISITE_ELIGIBILITY", "DEGREE_REQUIREMENT_STATUS"}:
        text = unicodedata.normalize("NFKC", question).upper()
        explicit = {f"{m[1]} {m[2]}" for m in re.finditer(r"(?<![A-Z0-9])([A-Z]{2,6})\s*[- ]?\s*(\d{3}[A-Z]?)(?![A-Z0-9])", text)}
        relevant = set(request.target_courses + request.completed_courses + request.concurrent_courses + request.in_progress_courses)
        if relevant - explicit:
            request.needs_clarification = True
            request.missing_information = ["Explicit course codes are required for the target and supplied coursework."]
    return request


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(
        description="TigerTrack schema-constrained semantic parser."
    )
    parser.add_argument("question", help="Natural-language user question.")
    parser.add_argument(
        "--model",
        default=DEFAULT_PARSER_MODEL,
        help=f"Gemini model ID (default: {DEFAULT_PARSER_MODEL})",
    )

    args = parser.parse_args()

    try:
        request = parse_user_request(question=args.question, model_name=args.model)
    except LocalInputBlocked as error:
        print(json.dumps({"status": error.decision.status, "message": str(error)}))
        return
    except Exception:
        from src.semantic_safety import UNAVAILABLE_MESSAGE
        print(json.dumps({"status": "SAFETY_UNAVAILABLE", "message": UNAVAILABLE_MESSAGE}))
        return

    print(json.dumps(request.model_dump(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
