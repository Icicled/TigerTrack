from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Iterable

from src.transfer.lookup import (
    DEFAULT_TRANSFER_FILE,
    evaluate_transfer_courses,
    find_ccbc_courses_for_towson,
    normalize_course_code,
)


# ---------------------------------------------------------------------------
# TigerTrack transfer statuses
# ---------------------------------------------------------------------------

EQUIVALENT_FOUND = "EQUIVALENT_FOUND"
ELECTIVE_CREDIT = "ELECTIVE_CREDIT"
REQUIRES_OFFICIAL_REVIEW = "REQUIRES_OFFICIAL_REVIEW"
SATISFIED = "SATISFIED"
NOT_SATISFIED = "NOT_SATISFIED"

PROGRAM = "Information Systems"

ELECTIVE_CODE_PATTERN = re.compile(
    r"^[A-Z]{2,6}\s+(?:TLL|TUL|T\d{2})$",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Classification helpers
# ---------------------------------------------------------------------------

def is_elective_equivalent(
    equivalent_code: str | None,
    equivalent_course: str | None = None,
) -> bool:
    """
    Return True when a Towson equivalency represents elective credit.

    Examples:
        COSC TLL -> True
        ITEC TLL -> True
        COSC 175 -> False
    """
    if equivalent_code and ELECTIVE_CODE_PATTERN.match(equivalent_code):
        return True

    if equivalent_course and "ELECTIVE" in equivalent_course.upper():
        return True

    return False


def _unique_nonempty(values: Iterable[str | None]) -> list[str]:
    """Return unique non-empty strings while preserving order."""
    result: list[str] = []
    seen: set[str] = set()

    for value in values:
        if not value or value in seen:
            continue

        result.append(value)
        seen.add(value)

    return result


# ---------------------------------------------------------------------------
# One-course resolution
# ---------------------------------------------------------------------------

def resolve_ccbc_course(
    course_code: str,
    workbook_path: str | Path = DEFAULT_TRANSFER_FILE,
) -> dict:
    """
    Resolve one CCBC course into a TigerTrack-friendly transfer result.

    Status rules:
    - EQUIVALENT_FOUND: one unambiguous Towson course mapping
    - ELECTIVE_CREDIT: one unambiguous elective-credit mapping
    - REQUIRES_OFFICIAL_REVIEW: no mapping, conflicting mappings, or an
      equivalency that cannot be safely classified

    Compound mappings are handled by evaluate_transfer_record(), because a
    single source course does not contain enough information to apply them.
    """
    normalized = normalize_course_code(course_code)

    raw = evaluate_transfer_courses(
        [normalized],
        workbook_path=workbook_path,
    )

    if raw["not_found"]:
        return {
            "source_course": normalized,
            "status": REQUIRES_OFFICIAL_REVIEW,
            "towson_courses": [],
            "message": (
                f"No CCBC-to-Towson equivalency was found for {normalized}. "
                "Official transfer review is required."
            ),
            "evidence": [],
            "warnings": ["No matching workbook row was found."],
        }

    if not raw["direct_matches"]:
        return {
            "source_course": normalized,
            "status": REQUIRES_OFFICIAL_REVIEW,
            "towson_courses": [],
            "message": (
                f"{normalized} may participate in a multi-course transfer "
                "rule. Evaluate the student's full transfer course record."
            ),
            "evidence": [],
            "warnings": [
                "Single-course resolution could not produce a direct mapping."
            ],
        }

    matches = raw["direct_matches"][0]["matches"]

    equivalent_codes = _unique_nonempty(
        match.get("equivalent_code") for match in matches
    )

    # Preserve every source row even when duplicated mappings agree.
    evidence = matches

    if not equivalent_codes:
        return {
            "source_course": normalized,
            "status": REQUIRES_OFFICIAL_REVIEW,
            "towson_courses": [],
            "message": (
                f"A workbook record exists for {normalized}, but its Towson "
                "equivalency could not be classified automatically."
            ),
            "evidence": evidence,
            "warnings": ["Equivalent course code could not be normalized."],
        }

    if len(equivalent_codes) > 1:
        return {
            "source_course": normalized,
            "status": REQUIRES_OFFICIAL_REVIEW,
            "towson_courses": equivalent_codes,
            "message": (
                f"{normalized} has multiple distinct Towson equivalencies in "
                "the source data. Official review is required."
            ),
            "evidence": evidence,
            "warnings": [
                "Multiple distinct equivalencies were found for one source "
                "course."
            ],
        }

    equivalent_code = equivalent_codes[0]

    elective = all(
        is_elective_equivalent(
            match.get("equivalent_code"),
            match.get("equivalent_course"),
        )
        for match in matches
        if match.get("equivalent_code") == equivalent_code
    )

    status = ELECTIVE_CREDIT if elective else EQUIVALENT_FOUND

    return {
        "source_course": normalized,
        "status": status,
        "towson_courses": [equivalent_code],
        "message": (
            f"{normalized} transfers as {equivalent_code}."
            if status == EQUIVALENT_FOUND
            else f"{normalized} transfers as {equivalent_code} elective credit."
        ),
        "evidence": evidence,
        "warnings": [],
    }


# ---------------------------------------------------------------------------
# Full transfer-record resolution
# ---------------------------------------------------------------------------

def evaluate_transfer_record(
    course_codes: Iterable[str],
    workbook_path: str | Path = DEFAULT_TRANSFER_FILE,
) -> dict:
    """
    Evaluate a student's CCBC transfer courses.

    Multi-course equivalency rules are applied before one-course mappings.
    This prevents cases such as CSIT 210 + CSIT 211 from being incorrectly
    treated as two standalone lower-level electives.
    """
    raw = evaluate_transfer_courses(
        course_codes,
        workbook_path=workbook_path,
    )

    mappings: list[dict] = []
    review_required = False
    found_exact = False
    found_elective = False

    # Compound rules are deterministic exact mappings.
    for combo in raw["combination_matches"]:
        mappings.append(
            {
                "type": "combination",
                "status": EQUIVALENT_FOUND,
                "source_courses": combo["source_courses"],
                "towson_courses": combo["towson_courses"],
                "description": combo["description"],
                "source_rows": combo["source_rows"],
                "comments": combo["comments"],
            }
        )
        found_exact = True

    # Resolve direct mappings already selected by lookup.py.
    for direct in raw["direct_matches"]:
        source_course = direct["source_course"]
        matches = direct["matches"]

        equivalent_codes = _unique_nonempty(
            match.get("equivalent_code") for match in matches
        )

        if not equivalent_codes or len(equivalent_codes) > 1:
            review_required = True
            mappings.append(
                {
                    "type": "direct",
                    "status": REQUIRES_OFFICIAL_REVIEW,
                    "source_courses": [source_course],
                    "towson_courses": equivalent_codes,
                    "evidence": matches,
                    "reason": (
                        "No classifiable equivalent course was found."
                        if not equivalent_codes
                        else "Multiple distinct equivalent courses were found."
                    ),
                }
            )
            continue

        equivalent_code = equivalent_codes[0]

        elective = all(
            is_elective_equivalent(
                match.get("equivalent_code"),
                match.get("equivalent_course"),
            )
            for match in matches
            if match.get("equivalent_code") == equivalent_code
        )

        status = ELECTIVE_CREDIT if elective else EQUIVALENT_FOUND

        mappings.append(
            {
                "type": "direct",
                "status": status,
                "source_courses": [source_course],
                "towson_courses": [equivalent_code],
                "evidence": matches,
            }
        )

        if elective:
            found_elective = True
        else:
            found_exact = True

    unresolved = list(raw["not_found"])

    if unresolved:
        review_required = True

    if review_required:
        overall_status = REQUIRES_OFFICIAL_REVIEW
    elif found_exact:
        overall_status = EQUIVALENT_FOUND
    elif found_elective:
        overall_status = ELECTIVE_CREDIT
    else:
        overall_status = REQUIRES_OFFICIAL_REVIEW

    return {
        "program": PROGRAM,
        "transfer_institution": raw["transfer_institution"],
        "receive_institution": raw["receive_institution"],
        "input_courses": raw["input_courses"],
        "status": overall_status,
        "mappings": mappings,
        "unresolved_courses": unresolved,
        "requires_official_review": review_required,
    }


# ---------------------------------------------------------------------------
# Reverse lookup
# ---------------------------------------------------------------------------

def find_ccbc_options_for_towson_course(
    towson_course: str,
    workbook_path: str | Path = DEFAULT_TRANSFER_FILE,
) -> dict:
    """
    Find CCBC course options that map to a specific Towson course.

    Both direct and compound equivalencies are returned. This supports
    questions such as:
        "What CCBC courses transfer as COSC 175?"
    """
    raw = find_ccbc_courses_for_towson(
        towson_course,
        workbook_path=workbook_path,
    )

    has_matches = bool(
        raw["direct_matches"] or raw["combination_matches"]
    )

    return {
        "towson_course": raw["towson_course"],
        "status": (
            EQUIVALENT_FOUND
            if has_matches
            else REQUIRES_OFFICIAL_REVIEW
        ),
        "direct_options": raw["direct_matches"],
        "combination_options": raw["combination_matches"],
        "comment_candidates": raw.get("comment_candidates", []),
        "comment_candidate_notice": "Notes mentioning the requested target are candidates, not automatic equivalents. Read the exact wording and keep every stated condition; the row course may not be the course named in a conditional mapping.",
        "requires_official_review": not has_matches,
    }


# ---------------------------------------------------------------------------
# Requirement matching
# ---------------------------------------------------------------------------

def transfer_satisfies_requirement(
    course_codes: Iterable[str],
    towson_course: str,
    workbook_path: str | Path = DEFAULT_TRANSFER_FILE,
) -> dict:
    """
    Determine whether the supplied CCBC courses satisfy an exact Towson course.

    This is intended for TigerTrack's TRANSFER_REQUIREMENT_MATCH intent.

    Examples:
        ["CSIT 210", "CSIT 211"], "COSC 236" -> SATISFIED
        ["CSIT 211"], "COSC 236" -> NOT_SATISFIED
    """
    target = normalize_course_code(towson_course)

    record = evaluate_transfer_record(
        course_codes,
        workbook_path=workbook_path,
    )

    exact_equivalents: set[str] = set()
    elective_equivalents: set[str] = set()

    for mapping in record["mappings"]:
        if mapping["status"] == EQUIVALENT_FOUND:
            exact_equivalents.update(mapping["towson_courses"])
        elif mapping["status"] == ELECTIVE_CREDIT:
            elective_equivalents.update(mapping["towson_courses"])

    if target in exact_equivalents:
        status = SATISFIED
        explanation = (
            f"The supplied CCBC coursework transfers as {target}, so the "
            f"{target} requirement is satisfied."
        )
    elif record["requires_official_review"]:
        status = REQUIRES_OFFICIAL_REVIEW
        explanation = (
            f"TigerTrack cannot determine whether the supplied coursework "
            f"satisfies {target} without official review."
        )
    else:
        status = NOT_SATISFIED
        explanation = (
            f"The supplied CCBC coursework does not transfer as {target}. "
            "Elective credit does not automatically satisfy an exact course "
            "requirement."
        )

    return {
        "target_towson_course": target,
        "status": status,
        "satisfied": status == SATISFIED,
        "exact_equivalents_found": sorted(exact_equivalents),
        "elective_equivalents_found": sorted(elective_equivalents),
        "explanation": explanation,
        "transfer_record": record,
    }


# ---------------------------------------------------------------------------
# Command-line test utility
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="TigerTrack transfer-equivalency service."
    )
    parser.add_argument(
        "courses",
        nargs="*",
        help='CCBC course codes, e.g. "CSIT 210" "CSIT 211"',
    )
    parser.add_argument(
        "--towson",
        help='Reverse lookup for a Towson course, e.g. "COSC 175"',
    )
    parser.add_argument(
        "--requirement",
        help=(
            'Check whether the supplied CCBC courses satisfy a Towson course, '
            'e.g. --requirement "COSC 236"'
        ),
    )
    parser.add_argument(
        "--workbook",
        type=Path,
        default=DEFAULT_TRANSFER_FILE,
        help="Path to CCBCTransferEquivalency.xlsx",
    )

    args = parser.parse_args()

    if args.towson:
        result = find_ccbc_options_for_towson_course(
            args.towson,
            workbook_path=args.workbook,
        )
    elif args.requirement:
        if not args.courses:
            parser.error(
                "--requirement requires at least one CCBC course."
            )

        result = transfer_satisfies_requirement(
            args.courses,
            args.requirement,
            workbook_path=args.workbook,
        )
    elif args.courses:
        result = evaluate_transfer_record(
            args.courses,
            workbook_path=args.workbook,
        )
    else:
        parser.error(
            "Provide CCBC course(s), --towson, or --requirement."
        )

    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
