from __future__ import annotations

import argparse
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Sequence

import pandas as pd


# ---------------------------------------------------------------------------
# Paths / workbook configuration
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parents[2]
DEFAULT_TRANSFER_FILE = (
    BASE_DIR
    / "data"
    / "structured"
    / "CCBCTransferEquivalency.xlsx"
)
SHEET_NAME = "EQInMyList"

CCBC_NAME = "COMMUNITY COLLEGE OF BALTIMORE COUNTY"
TOWSON_NAME = "TOWSON UNIVERSITY UNDERGRADUATE"

REQUIRED_COLUMNS = {
    "Transfer Institution",
    "Transfer Course",
    "Receive Institution",
    "Equivalent Course",
    "Comments",
    "Begin Date",
    "End Date",
}

# Handles normal course codes (CSIT 210), no-space input (CSIT210),
# and common Towson elective codes such as COSC TLL.
COURSE_CODE_PATTERN = re.compile(
    r"\b([A-Z]{2,6})\s*([0-9]{3}[A-Z]?|TLL|TUL|T\d{2})\b",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Project-relevant compound equivalency rules
# ---------------------------------------------------------------------------
#
# These rules are explicitly documented in the CCBC equivalency workbook's
# Comments column. They are kept deterministic here so TigerTrack does not
# rely on an LLM to infer multi-course equivalencies from prose.
#
# IMPORTANT:
# - The Information Systems project scope uses the COSC mapping for
#   CSIT 210 + CSIT 211.
# - The workbook separately notes an Information Technology-major exception
#   for CSIT 210. TigerTrack should not apply that IT-major exception to the
#   Information Systems program.
# ---------------------------------------------------------------------------

COMBINATION_RULES = (
    {
        "rule_id": "CSIT_210_211_TO_COSC_236_237",
        "requires": ("CSIT 210", "CSIT 211"),
        "equivalents": ("COSC 236", "COSC 237"),
        "description": (
            "CSIT 210 and CSIT 211 together transfer as "
            "COSC 236 and COSC 237."
        ),
    },
    {
        "rule_id": "CSIT_134_154_TO_ITEC_315",
        "requires": ("CSIT 134", "CSIT 154"),
        "equivalents": ("ITEC 315",),
        "description": "CSIT 134 and CSIT 154 together transfer as ITEC 315.",
    },
    {
        "rule_id": "CSIT_154_156_TO_ITEC_315",
        "requires": ("CSIT 154", "CSIT 156"),
        "equivalents": ("ITEC 315",),
        "description": "CSIT 154 and CSIT 156 together transfer as ITEC 315.",
    },
    {
        "rule_id": "CSIT_154_254_TO_ITEC_315",
        "requires": ("CSIT 154", "CSIT 254"),
        "equivalents": ("ITEC 315",),
        "description": "CSIT 154 and CSIT 254 together transfer as ITEC 315.",
    },
)


# ---------------------------------------------------------------------------
# Normalization helpers
# ---------------------------------------------------------------------------

def extract_course_code(value: object) -> str | None:
    """
    Extract and normalize the first recognizable course code from a value.

    Examples:
        "CSIT210" -> "CSIT 210"
        "CSIT 210 INTRODUCTION TO PROGRAMMING (4)" -> "CSIT 210"
        "COSC TLL LOWER LEVEL ELECTIVE" -> "COSC TLL"

    Returns None when no recognizable course code is present.
    """
    if value is None or pd.isna(value):
        return None

    text = re.sub(r"\s+", " ", str(value).strip().upper())
    match = COURSE_CODE_PATTERN.search(text)

    if not match:
        return None

    return f"{match.group(1).upper()} {match.group(2).upper()}"


def normalize_course_code(value: str) -> str:
    """
    Normalize user-entered course text into a canonical course code.

    Raises:
        ValueError: if a course code cannot be recognized.
    """
    code = extract_course_code(value)
    if not code:
        raise ValueError(f"Could not recognize a course code from: {value!r}")
    return code


def _clean_optional_text(value: object) -> str | None:
    """Convert empty/NaN spreadsheet values to None and trim text."""
    if value is None or pd.isna(value):
        return None

    text = str(value).strip()
    return text or None


def _date_to_iso(value: object) -> str | None:
    """Return a spreadsheet date as YYYY-MM-DD, or None when blank."""
    if value is None or pd.isna(value):
        return None

    timestamp = pd.to_datetime(value, errors="coerce")
    if pd.isna(timestamp):
        return None

    return timestamp.date().isoformat()


# ---------------------------------------------------------------------------
# Workbook loading
# ---------------------------------------------------------------------------

@lru_cache(maxsize=4)
def load_transfer_data(
    workbook_path: str | Path = DEFAULT_TRANSFER_FILE,
) -> pd.DataFrame:
    """
    Load and normalize the CCBC -> Towson transfer equivalency workbook.

    The returned DataFrame includes:
        source_row
        transfer_code
        equivalent_code

    Source row numbers use Excel numbering, including the header row. This
    makes results easy to trace back to the original workbook.
    """
    workbook_path = Path(workbook_path)

    if not workbook_path.exists():
        raise FileNotFoundError(
            "CCBC transfer equivalency workbook was not found at "
            f"{workbook_path}. Place it there or pass workbook_path explicitly."
        )

    data = pd.read_excel(workbook_path, sheet_name=SHEET_NAME)

    missing_columns = REQUIRED_COLUMNS.difference(data.columns)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns))
        raise ValueError(
            "CCBC transfer workbook is missing required column(s): "
            f"{missing}"
        )

    data = data.copy()

    # Excel row 1 is the header, so the first data record is row 2.
    data["source_row"] = range(2, len(data) + 2)
    data["transfer_code"] = data["Transfer Course"].apply(extract_course_code)
    data["equivalent_code"] = data["Equivalent Course"].apply(
        extract_course_code
    )

    # This module is intentionally scoped to the CCBC -> Towson workbook.
    data = data[
        (data["Transfer Institution"].astype(str).str.strip() == CCBC_NAME)
        & (data["Receive Institution"].astype(str).str.strip() == TOWSON_NAME)
    ].copy()

    return data


# ---------------------------------------------------------------------------
# Row/result serialization
# ---------------------------------------------------------------------------

def _row_to_result(row: pd.Series) -> dict:
    """Convert one workbook row into a JSON-friendly result dictionary."""
    return {
        "source_row": int(row["source_row"]),
        "transfer_institution": str(row["Transfer Institution"]).strip(),
        "transfer_course": str(row["Transfer Course"]).strip(),
        "transfer_code": row["transfer_code"],
        "receive_institution": str(row["Receive Institution"]).strip(),
        "equivalent_course": str(row["Equivalent Course"]).strip(),
        "equivalent_code": row["equivalent_code"],
        "comments": _clean_optional_text(row["Comments"]),
        "begin_date": _date_to_iso(row["Begin Date"]),
        "end_date": _date_to_iso(row["End Date"]),
    }


def _source_evidence_for_courses(
    course_codes: Sequence[str],
    workbook_path: str | Path = DEFAULT_TRANSFER_FILE,
) -> tuple[list[int], list[str]]:
    """
    Collect workbook row numbers and comments that support a compound rule.

    Row numbers are retained for every source course. Comments are included
    only when they mention every course in the compound rule so unrelated
    notes on the same source course are not presented as rule evidence.
    """
    data = load_transfer_data(workbook_path)
    source_rows: list[int] = []
    comments: list[str] = []

    compact_codes = [
        code.replace(" ", "").upper()
        for code in course_codes
    ]

    for code in course_codes:
        matches = data[data["transfer_code"] == code]

        for _, row in matches.iterrows():
            source_rows.append(int(row["source_row"]))

            comment = _clean_optional_text(row["Comments"])
            if not comment:
                continue

            compact_comment = re.sub(
                r"[^A-Z0-9]",
                "",
                comment.upper(),
            )

            if (
                all(
                    compact_code in compact_comment
                    for compact_code in compact_codes
                )
                and comment not in comments
            ):
                comments.append(comment)

    return sorted(set(source_rows)), comments


# ---------------------------------------------------------------------------
# Direct equivalency lookup
# ---------------------------------------------------------------------------

def lookup_course(
    course_code: str,
    workbook_path: str | Path = DEFAULT_TRANSFER_FILE,
) -> list[dict]:
    """
    Return all direct workbook matches for one CCBC course.

    A list is returned intentionally because a small number of workbook
    course codes have multiple rows. TigerTrack should not silently choose
    one when the source data itself is ambiguous.
    """
    normalized = normalize_course_code(course_code)
    data = load_transfer_data(workbook_path)

    matches = data[data["transfer_code"] == normalized]

    return [_row_to_result(row) for _, row in matches.iterrows()]


def find_ccbc_courses_for_towson(
    towson_course: str,
    workbook_path: str | Path = DEFAULT_TRANSFER_FILE,
) -> dict:
    """
    Reverse lookup: find CCBC course(s) that can map to a Towson course.

    Returns both:
    - direct workbook mappings
    - compound mappings encoded in COMBINATION_RULES

    Example:
        COSC 175 -> direct matches such as CSIT 111, CSIT 214, CSIT 216
        COSC 236 -> compound match CSIT 210 + CSIT 211
    """
    normalized_target = normalize_course_code(towson_course)
    data = load_transfer_data(workbook_path)

    direct_matches = data[data["equivalent_code"] == normalized_target]
    direct_results = [
        _row_to_result(row) for _, row in direct_matches.iterrows()
    ]

    comment_results = []
    for _, row in data.iterrows():
        if row["equivalent_code"] == normalized_target:
            continue
        comment = _clean_optional_text(row["Comments"])
        if comment and normalized_target in {f"{m[1].upper()} {m[2].upper()}" for m in COURSE_CODE_PATTERN.finditer(comment)}:
            comment_results.append(_row_to_result(row))

    combination_results = []

    for rule in COMBINATION_RULES:
        if normalized_target not in rule["equivalents"]:
            continue

        source_rows, comments = _source_evidence_for_courses(
            rule["requires"],
            workbook_path,
        )

        combination_results.append(
            {
                "rule_id": rule["rule_id"],
                "source_courses": list(rule["requires"]),
                "towson_courses": list(rule["equivalents"]),
                "description": rule["description"],
                "source_rows": source_rows,
                "comments": comments,
            }
        )

    return {
        "towson_course": normalized_target,
        "direct_matches": direct_results,
        "combination_matches": combination_results,
        "comment_candidates": comment_results,
    }


# ---------------------------------------------------------------------------
# Compound-rule handling
# ---------------------------------------------------------------------------

def find_combination_rules(course_codes: Iterable[str]) -> list[dict]:
    """
    Return every compound rule satisfied by the supplied CCBC courses.

    This function does not consume courses or resolve overlaps. It is useful
    for inspection/debugging. evaluate_transfer_courses() performs the
    deterministic non-overlapping evaluation used by TigerTrack.
    """
    normalized_courses = {
        normalize_course_code(course) for course in course_codes
    }

    matches = []

    for rule in COMBINATION_RULES:
        required = set(rule["requires"])
        if required.issubset(normalized_courses):
            matches.append(dict(rule))

    return matches


def evaluate_transfer_courses(
    course_codes: Iterable[str],
    workbook_path: str | Path = DEFAULT_TRANSFER_FILE,
) -> dict:
    """
    Evaluate a collection of CCBC courses.

    Compound rules are applied before direct one-course mappings. Courses used
    in a compound rule are not also returned as standalone direct mappings.

    The combination rules are processed in the deterministic order defined in
    COMBINATION_RULES. This mainly matters for the overlapping ITEC 315 rules
    that all use CSIT 154.
    """
    normalized_courses: list[str] = []
    seen: set[str] = set()

    for course in course_codes:
        normalized = normalize_course_code(course)
        if normalized not in seen:
            normalized_courses.append(normalized)
            seen.add(normalized)

    available = set(normalized_courses)
    consumed: set[str] = set()
    combination_matches: list[dict] = []

    for rule in COMBINATION_RULES:
        required = set(rule["requires"])

        if not required.issubset(available - consumed):
            continue

        source_rows, comments = _source_evidence_for_courses(
            rule["requires"],
            workbook_path,
        )

        combination_matches.append(
            {
                "type": "combination",
                "rule_id": rule["rule_id"],
                "source_courses": list(rule["requires"]),
                "towson_courses": list(rule["equivalents"]),
                "description": rule["description"],
                "source_rows": source_rows,
                "comments": comments,
            }
        )

        consumed.update(required)

    direct_matches: list[dict] = []
    not_found: list[str] = []

    for course in normalized_courses:
        if course in consumed:
            continue

        matches = lookup_course(course, workbook_path)

        if not matches:
            not_found.append(course)
            continue

        direct_matches.append(
            {
                "type": "direct",
                "source_course": course,
                "matches": matches,
            }
        )

    return {
        "transfer_institution": CCBC_NAME,
        "receive_institution": TOWSON_NAME,
        "input_courses": normalized_courses,
        "combination_matches": combination_matches,
        "direct_matches": direct_matches,
        "not_found": not_found,
    }


# ---------------------------------------------------------------------------
# Command-line test utility
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="TigerTrack CCBC -> Towson transfer-equivalency lookup."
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
        "--workbook",
        type=Path,
        default=DEFAULT_TRANSFER_FILE,
        help="Path to CCBCTransferEquivalency.xlsx",
    )

    args = parser.parse_args()

    if args.towson:
        result = find_ccbc_courses_for_towson(
            args.towson,
            args.workbook,
        )
    elif args.courses:
        result = evaluate_transfer_courses(
            args.courses,
            args.workbook,
        )
    else:
        parser.error("Provide at least one CCBC course or use --towson.")

    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
