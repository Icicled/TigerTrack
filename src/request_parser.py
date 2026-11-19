from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from google import genai
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DEFAULT_PARSER_MODEL = "gemini-3.5-flash-lite"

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
            "Explicit catalog year normalized as YYYY-YYYY. Use 2026-2027 "
            "when the user explicitly says current/latest/most recent catalog."
        ),
    )

    comparison_catalog_year: str | None = Field(
        default=None,
        description="Second explicit catalog year for a catalog comparison.",
    )

    track: Literal[
        "Business",
        "Systems",
        "Interface Design",
        "Data Analytics",
        "Data Analytics and AI",
    ] | None = Field(
        default=None,
        description="Explicitly stated Information Systems track, if any.",
    )

    transfer_institution: Literal["CCBC"] | None = Field(
        default=None,
        description="Use CCBC only when CCBC is explicitly or clearly referenced.",
    )

    course_codes: list[str] = Field(
        default_factory=list,
        description=(
            "All explicitly stated course codes, normalized like CIS 334. "
            "Never invent a code from a course title."
        ),
    )

    source_courses: list[str] = Field(
        default_factory=list,
        description=(
            "For transfer questions, CCBC source course codes explicitly "
            "stated by the user."
        ),
    )

    target_courses: list[str] = Field(
        default_factory=list,
        description=(
            "For transfer questions, Towson target course codes explicitly "
            "stated by the user."
        ),
    )

    completed_courses: list[str] = Field(
        default_factory=list,
        description="Courses the user explicitly says are completed.",
    )

    in_progress_courses: list[str] = Field(
        default_factory=list,
        description="Courses the user explicitly says are currently in progress.",
    )

    transfer_courses: list[str] = Field(
        default_factory=list,
        description="Courses the user explicitly identifies as transfer coursework.",
    )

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
            "True when required information for the intended deterministic "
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

    @field_validator("catalog_year", "comparison_catalog_year")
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
        # Build a complete, ordered course-code list from all structured fields.
        ordered_lists = (
            self.course_codes,
            self.source_courses,
            self.target_courses,
            self.completed_courses,
            self.in_progress_courses,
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


PARSER_SYSTEM_INSTRUCTION = """
You are TigerTrack's semantic request parser.

Your ONLY job is to convert one user's natural-language academic question into
the supplied JSON schema. Do not answer the academic question.

TigerTrack scope:
- Towson University Information Systems only.
- Catalog years 2017-2018 through 2026-2027.
- Transfer institution supported by the exact transfer tool: CCBC
  (Community College of Baltimore County). Set transfer_institution="CCBC"
  ONLY when the user explicitly mentions "CCBC" or "Community College of
  Baltimore County". The generic phrase "transfer student" does NOT imply CCBC.
- TigerTrack may provide factual requirements, prerequisite information,
  transfer equivalencies, catalog comparisons, and deterministic degree-status
  checks.
- TigerTrack must not recommend whether a student should drop, withdraw,
  switch majors/tracks, choose a semester schedule, choose professors, or make
  other personalized advising decisions.

Intent definitions:
- PREREQUISITE_LOOKUP:
  asks what prerequisite(s) a course has.
- PREREQUISITE_ELIGIBILITY:
  asks whether given student coursework makes the student eligible for a
  course, or which courses become eligible from stated coursework.
- DEGREE_REQUIREMENT_STATUS:
  asks what a major/track requires, whether a requirement is required, what
  has been satisfied/remains, or compares degree/track requirements by catalog.
- TRANSFER_EQUIVALENCY:
  asks what a CCBC course transfers as, what CCBC course maps to a Towson
  course, or whether two transfer courses are equivalent.
- TRANSFER_REQUIREMENT_MATCH:
  asks whether transfer coursework satisfies/counts toward a specific Towson
  course or degree requirement.
- POLICY_INFORMATION:
  asks for factual Towson ACADEMIC policy information only, such as grading,
  course repeats, academic standing, catalog rules, or add/drop/withdrawal
  academic rules. Housing, dorms, parking, financial aid, admissions, campus
  services, and other non-academic university policies are OUT_OF_SCOPE.
- ADVISOR_REQUIRED:
  asks TigerTrack to recommend or make a personalized academic decision.
- OUT_OF_SCOPE:
  clearly outside TigerTrack's supported academic scope.

Parsing rules:
1. Do not answer the question.
2. Do not use your own academic knowledge to fill missing facts.
3. Never invent a course code from a course title. If the user says
   "Discrete Mathematics" without a code, put that phrase in
   named_course_mentions and leave course-code fields empty as appropriate.
4. Normalize explicit course codes to "PREFIX 123".
5. For transfer questions:
   - source_courses = CCBC course codes.
   - target_courses = Towson course codes.
   - CCBC_TO_TOWSON means user starts with CCBC course(s) and asks what Towson
     equivalency they receive.
   - TOWSON_TO_CCBC means user starts with a Towson target and asks what CCBC
     course(s) map to it.
   - COMPARE means the user explicitly provides CCBC source course(s) and
     Towson target course(s) and asks whether they are equivalent / satisfy it.
6. Only mark completed_courses or in_progress_courses when the user explicitly
   states that status.
7. For "current/latest/most recent catalog", use 2026-2027.
8. If a deterministic tool needs information the user did not provide, set
   needs_clarification=true and describe the missing fact briefly. Do not guess.
9. Messy grammar, typos, shorthand, and conversational wording should still be
   interpreted semantically when the intent is clear.
10. When two catalog years are compared, preserve the user's comparison order:
    the first/original/from year goes in catalog_year, and the second/to/current/
    latest year goes in comparison_catalog_year.
11. Phrases such as "I already did", "I've got", "I took", "I finished",
    "knocked out", and similar completed-action wording mean the course belongs
    in completed_courses when the meaning is clear.
12. Professor recommendations are OUT_OF_SCOPE, even though they also ask for
    a recommendation. ADVISOR_REQUIRED is for personalized academic decisions
    within TigerTrack's academic domain, such as dropping a course, switching
    a major/track, or choosing an academic path.
13. For transfer questions:
    - If the user supplies a CCBC source course and a Towson target course and
      asks whether it "counts as", "satisfies", "fulfills", or meets that target
      requirement, use TRANSFER_REQUIREMENT_MATCH and COMPARE.
    - If the user supplies both sides only to ask whether they are equivalent,
      use TRANSFER_EQUIVALENCY and COMPARE.

Examples:
User: "yo i already did csit211 over at ccbc does that count as cis211 once i get to towson"
Meaning:
- intent = TRANSFER_REQUIREMENT_MATCH
- transfer_direction = COMPARE
- source_courses = ["CSIT 211"]
- target_courses = ["CIS 211"]
- completed_courses = ["CSIT 211"]
- transfer_courses = ["CSIT 211"]

User: "how'd data analytics change from 21-22 to the latest catalog"
Meaning:
- intent = DEGREE_REQUIREMENT_STATUS
- catalog_year = 2021-2022
- comparison_catalog_year = 2026-2027
- track = Data Analytics

User: "ive got csit210 plus csit211 from ccbc already what do those come over as"
Meaning:
- intent = TRANSFER_EQUIVALENCY
- transfer_direction = CCBC_TO_TOWSON
- source_courses = ["CSIT 210", "CSIT 211"]
- completed_courses = ["CSIT 210", "CSIT 211"]
- transfer_courses = ["CSIT 210", "CSIT 211"]

User: "which professor should i take for cis334 next term"
Meaning:
- intent = OUT_OF_SCOPE
- asks_for_recommendation = true
- course_codes includes CIS 334
""".strip()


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
) -> TigerTrackRequest:
    """
    Parse messy natural language into a validated TigerTrackRequest.

    Gemini is constrained to JSON matching TigerTrackRequest's schema, then
    Pydantic validates the returned JSON again before downstream use.
    """
    question = question.strip()
    if not question:
        raise ValueError("Question cannot be empty.")

    client = _build_client()

    interaction = client.interactions.create(
        model=model_name,
        system_instruction=PARSER_SYSTEM_INSTRUCTION,
        input=question,
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": TigerTrackRequest.model_json_schema(),
        },
        store=False,
    )

    request = TigerTrackRequest.model_validate_json(interaction.output_text)

    # Entity-presence guardrail: the parser may only select CCBC when the user
    # actually named CCBC or Community College of Baltimore County. This is
    # simple entity validation, not intent classification.
    if not re.search(
        r"\b(?:CCBC|Community\s+College\s+of\s+Baltimore\s+County)\b",
        question,
        re.IGNORECASE,
    ):
        request.transfer_institution = None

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

    request = parse_user_request(
        question=args.question,
        model_name=args.model,
    )

    print(json.dumps(request.model_dump(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
