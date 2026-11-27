from __future__ import annotations

from typing import Any

from src.orchestrator import dispatch_question
from src.semantic_safety import SAFETY_MESSAGES, safety_stopped
from src.request_parser import DEFAULT_PARSER_MODEL


def ask_enhanced(
    question: str,
    parser_model: str = DEFAULT_PARSER_MODEL,
    *, context=None, generate_title=False, on_safety_clear=None,
) -> dict[str, Any]:
    """
    Run one TigerTrack enhanced-system request.

    Current connected capabilities:
    - Structured Gemini request parsing
    - Deterministic transfer equivalency service
    - Advisor / out-of-scope boundaries

    Catalog requests retrieve evidence; the fully enhanced mode interprets it.
    """
    return dispatch_question(
        question=question,
        parser_model=parser_model,
        allow_fallback=True,
        **({"context": context} if context is not None else {}),
        **({"generate_title": True} if generate_title else {}),
        **({"on_safety_clear": on_safety_clear} if on_safety_clear is not None else {}),
    )


def build_user_summary(payload: dict[str, Any]) -> str:
    """
    Convert an orchestrator payload into a concise user-facing response.

    This formatter is deterministic. It does not invent academic information.
    Later, TigerTrack can optionally add an LLM explanation layer on top of
    these structured results.
    """
    result = payload.get("result", {})
    status = result.get("status")

    if safety_stopped(payload):
        return SAFETY_MESSAGES[status]

    if status in {"RAG_UNAVAILABLE", "RAG_NO_EVIDENCE"}:
        return result["message"]
    if status in {"RAG_EVIDENCE_RETRIEVED", "RAG_PARTIAL_EVIDENCE"}:
        return ("I retrieved catalog passages, but a generated interpretation is not available. "
                "You can inspect the retrieved evidence below. I cannot determine your requirements from it without the response model.")

    # ---------------------------------------------------------
    # Generic boundary / placeholder responses
    # ---------------------------------------------------------

    if status in {
        "ADVISOR_REQUIRED",
        "OUT_OF_SCOPE",
        "ACADEMIC_CONVERSATION",
        "NOT_IMPLEMENTED",
        "INSUFFICIENT_INFORMATION",
    }:
        return result.get(
            "message",
            "TigerTrack could not complete this request.",
        )

    # ---------------------------------------------------------
    # Transfer requirement match
    # ---------------------------------------------------------

    if "target_towson_course" in result and "satisfied" in result:
        target = result["target_towson_course"]
        if result["satisfied"]:
            return (
                f"Yes. The supplied CCBC coursework satisfies **{target}** "
                "based on the transfer equivalency data."
            )

        if status == "REQUIRES_OFFICIAL_REVIEW":
            return result.get(
                "explanation",
                f"TigerTrack cannot determine whether the coursework satisfies "
                f"**{target}** without official review.",
            )

        return result.get(
            "explanation",
            f"No. The supplied CCBC coursework does not satisfy **{target}**.",
        )

    # ---------------------------------------------------------
    # Reverse transfer lookup: Towson -> CCBC
    # ---------------------------------------------------------

    if "towson_course" in result and "direct_options" in result:
        target = result["towson_course"]
        direct = result.get("direct_options", [])
        combos = result.get("combination_options", [])

        lines = [f"CCBC options that transfer toward **{target}**:"]

        for match in direct:
            source = match.get("transfer_code", "Unknown course")
            equivalent = match.get("equivalent_code", target)
            lines.append(f"- **{source}** → **{equivalent}**")

        for combo in combos:
            sources = " + ".join(combo.get("source_courses", []))
            targets = " + ".join(combo.get("towson_courses", []))
            lines.append(f"- **{sources}** → **{targets}**")

        for candidate in result.get("comment_candidates", []):
            lines.append(f"- Note-only candidate **{candidate['transfer_code']}** (standard mapping {candidate['equivalent_code']}): {candidate['comments']} — not an automatic equivalency.")

        if not direct and not combos and not result.get("comment_candidates"):
            lines.append(
                "- No matching CCBC equivalency was found in the current "
                "transfer dataset."
            )

        return "\n".join(lines)

    # ---------------------------------------------------------
    # Transfer record: CCBC -> Towson
    # ---------------------------------------------------------

    if "mappings" in result and "input_courses" in result:
        mappings = result.get("mappings", [])

        if not mappings:
            unresolved = result.get("unresolved_courses", [])
            if unresolved:
                return (
                    "No transfer equivalency was found for: "
                    + ", ".join(f"**{course}**" for course in unresolved)
                    + "."
                )

            return "No transfer equivalency result was produced."

        lines = ["Transfer result:"]

        for mapping in mappings:
            sources = " + ".join(mapping.get("source_courses", []))
            targets = " + ".join(mapping.get("towson_courses", []))
            mapping_status = mapping.get("status")

            if targets:
                lines.append(
                    f"- **{sources}** → **{targets}** "
                    f"(`{mapping_status}`)"
                )
            else:
                lines.append(
                    f"- **{sources}** requires additional review."
                )

        if result.get("requires_official_review"):
            lines.append(
                "\nSome coursework requires official transfer review."
            )

        return "\n".join(lines)

    # ---------------------------------------------------------
    # Transfer comparison
    # ---------------------------------------------------------

    if "comparisons" in result and "transfer_record" in result:
        lines = []

        for comparison in result["comparisons"]:
            target = comparison["target_towson_course"]
            matches = comparison["matches_requested_target"]

            if matches:
                lines.append(
                    f"Yes. The CCBC coursework maps directly to **{target}**."
                )
            else:
                lines.append(
                    f"No. The CCBC coursework does not map directly to "
                    f"**{target}**."
                )

        exact = result.get("exact_equivalents_found", [])
        electives = result.get("elective_equivalents_found", [])

        if exact:
            lines.append(
                "\nActual exact equivalencies found: "
                + ", ".join(f"**{course}**" for course in exact)
            )

        if electives:
            lines.append(
                "\nElective credit found: "
                + ", ".join(f"**{course}**" for course in electives)
            )

        return "\n".join(lines)

    # ---------------------------------------------------------
    # Last-resort structured-result display message
    # ---------------------------------------------------------

    return (
        "TigerTrack produced a structured result. "
        "Open **Request details** below to inspect it."
    )


def collect_transfer_evidence(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """
    Extract workbook evidence rows from a transfer result for UI display.
    """
    result = payload.get("result", {})
    evidence: list[dict[str, Any]] = []

    def add_match(match: dict[str, Any]) -> None:
        evidence.append(
            {
                "Row": match.get("source_row"),
                "CCBC Course": match.get("transfer_code"),
                "Towson Equivalent": match.get("equivalent_code"),
                "Comments": match.get("comments"),
            }
        )

    if "direct_options" in result:
        for match in result.get("direct_options", []) + result.get("comment_candidates", []):
            add_match(match)

    if "mappings" in result:
        for mapping in result.get("mappings", []):
            for match in mapping.get("evidence", []):
                add_match(match)

            if mapping.get("type") == "combination":
                rows = mapping.get("source_rows", [])
                sources = mapping.get("source_courses", [])
                targets = mapping.get("towson_courses", [])
                comments = mapping.get("comments", [])

                evidence.append(
                    {
                        "Row": ", ".join(str(row) for row in rows),
                        "CCBC Course": " + ".join(sources),
                        "Towson Equivalent": " + ".join(targets),
                        "Comments": " | ".join(comments),
                    }
                )

    transfer_record = result.get("transfer_record")
    if isinstance(transfer_record, dict):
        for mapping in transfer_record.get("mappings", []):
            for match in mapping.get("evidence", []):
                add_match(match)

            if mapping.get("type") == "combination":
                evidence.append(
                    {
                        "Row": ", ".join(
                            str(row)
                            for row in mapping.get("source_rows", [])
                        ),
                        "CCBC Course": " + ".join(
                            mapping.get("source_courses", [])
                        ),
                        "Towson Equivalent": " + ".join(
                            mapping.get("towson_courses", [])
                        ),
                        "Comments": " | ".join(
                            mapping.get("comments", [])
                        ),
                    }
                )

    # Deduplicate exact evidence rows.
    unique: list[dict[str, Any]] = []
    seen: set[tuple] = set()

    for row in evidence:
        key = (
            row.get("Row"),
            row.get("CCBC Course"),
            row.get("Towson Equivalent"),
            row.get("Comments"),
        )
        if key not in seen:
            unique.append(row)
            seen.add(key)

    return unique
