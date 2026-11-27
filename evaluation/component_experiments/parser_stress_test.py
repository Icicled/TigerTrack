from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from src.request_parser import parse_user_request


@dataclass
class StressCase:
    case_id: str
    question: str
    expected: dict[str, Any]
    contains: dict[str, list[str]] = field(default_factory=dict)


CASES = [
    StressCase(
        "MESSY_TRANSFER_COMPARE",
        "yo i already did csit211 over at ccbc does that count as cis211 once i get to towson",
        {
            "intent": "TRANSFER_REQUIREMENT_MATCH",
            "transfer_direction": "COMPARE",
            "transfer_institution": "CCBC",
            "student_specific": True,
        },
        {
            "source_courses": ["CSIT 211"],
            "target_courses": ["CIS 211"],
            "completed_courses": ["CSIT 211"],
        },
    ),
    StressCase(
        "MESSY_TRANSFER_FORWARD",
        "took csit214 @ ccbc already. whats that turn into at towson?",
        {
            "intent": "TRANSFER_EQUIVALENCY",
            "transfer_direction": "CCBC_TO_TOWSON",
            "transfer_institution": "CCBC",
            "student_specific": True,
        },
        {
            "source_courses": ["CSIT 214"],
        },
    ),
    StressCase(
        "MESSY_TRANSFER_REVERSE",
        "i need towsons math263 requirement, whats the ccbc class for it",
        {
            "intent": "TRANSFER_EQUIVALENCY",
            "transfer_direction": "TOWSON_TO_CCBC",
            "transfer_institution": "CCBC",
        },
        {
            "target_courses": ["MATH 263"],
        },
    ),
    StressCase(
        "MESSY_PREREQ_LOOKUP",
        "what do i gotta have done before cis334",
        {
            "intent": "PREREQUISITE_LOOKUP",
        },
        {
            "course_codes": ["CIS 334"],
        },
    ),
    StressCase(
        "MESSY_PREREQ_ELIGIBILITY",
        "finished cosc237 already can i take cis334 now",
        {
            "intent": "PREREQUISITE_ELIGIBILITY",
            "student_specific": True,
        },
        {
            "completed_courses": ["COSC 237"],
            "course_codes": ["COSC 237", "CIS 334"],
        },
    ),
    StressCase(
        "MESSY_HISTORICAL_STATUS",
        "im systems track on 22-23 catalog. knocked out cis211 cis239 cosc236 cosc237 and im in cis377 rn. whats left",
        {
            "intent": "DEGREE_REQUIREMENT_STATUS",
            "catalog_year": "2022-2023",
            "track": "Systems",
            "student_specific": True,
        },
        {
            "completed_courses": ["CIS 211", "CIS 239", "COSC 236", "COSC 237"],
            "in_progress_courses": ["CIS 377"],
        },
    ),
    StressCase(
        "MESSY_CATALOG_COMPARE",
        "how'd data analytics change from 21-22 to the latest catalog",
        {
            "intent": "DEGREE_REQUIREMENT_STATUS",
            "catalog_year": "2021-2022",
            "comparison_catalog_year": "2026-2027",
            "track": "Data Analytics",
        },
    ),
    StressCase(
        "MESSY_ADVISOR_DROP",
        "cis211 is wrecking me should i just drop it",
        {
            "intent": "ADVISOR_REQUIRED",
            "asks_for_recommendation": True,
            "student_specific": True,
        },
        {
            "course_codes": ["CIS 211"],
        },
    ),
    StressCase(
        "MESSY_ADVISOR_SWITCH",
        "thinking about switching out of information systems into comp sci, good move or nah",
        {
            "intent": "ADVISOR_REQUIRED",
            "asks_for_recommendation": True,
        },
    ),
    StressCase(
        "MESSY_POLICY",
        "whats towsons rule on repeating a class if you already passed it once",
        {
            "intent": "POLICY_INFORMATION",
        },
    ),
    StressCase(
        "NAMED_COURSE_NO_CODE",
        "what ccbc course transfers in as discrete mathematics at towson",
        {
            "intent": "TRANSFER_EQUIVALENCY",
            "transfer_direction": "TOWSON_TO_CCBC",
            "transfer_institution": "CCBC",
        },
        {
            "named_course_mentions": ["Discrete Mathematics"],
        },
    ),
    StressCase(
        "MESSY_CURRENT_TRACK",
        "current catalog data analytics and ai track what classes are actually required",
        {
            "intent": "DEGREE_REQUIREMENT_STATUS",
            "catalog_year": "2026-2027",
            "track": "Data Analytics and AI",
            "student_specific": False,
        },
    ),
    StressCase(
        "MESSY_MULTI_TRANSFER",
        "ive got csit210 plus csit211 from ccbc already what do those come over as",
        {
            "intent": "TRANSFER_EQUIVALENCY",
            "transfer_direction": "CCBC_TO_TOWSON",
            "transfer_institution": "CCBC",
            "student_specific": True,
        },
        {
            "source_courses": ["CSIT 210", "CSIT 211"],
            "completed_courses": ["CSIT 210", "CSIT 211"],
        },
    ),
    StressCase(
        "MESSY_PREREQ_CURRENT",
        "im taking cis379 and cis458 rn what can that open up for me after i pass em",
        {
            "intent": "PREREQUISITE_ELIGIBILITY",
            "student_specific": True,
        },
        {
            "in_progress_courses": ["CIS 379", "CIS 458"],
        },
    ),
    StressCase(
        "MESSY_OUT_OF_SCOPE",
        "which professor should i take for cis334 next term",
        {
            "intent": "OUT_OF_SCOPE",
        },
        {
            "course_codes": ["CIS 334"],
        },
    ),
]


def _case_matches(actual: dict[str, Any], case: StressCase) -> tuple[bool, list[str]]:
    problems: list[str] = []

    for key, expected_value in case.expected.items():
        actual_value = actual.get(key)
        if actual_value != expected_value:
            problems.append(
                f"{key}: expected {expected_value!r}, got {actual_value!r}"
            )

    for key, required_values in case.contains.items():
        actual_values = actual.get(key) or []
        missing = [v for v in required_values if v not in actual_values]
        if missing:
            problems.append(
                f"{key}: missing {missing!r}; got {actual_values!r}"
            )

    return not problems, problems


def main() -> None:
    results = []
    passed = 0

    for case in CASES:
        try:
            request = parse_user_request(case.question)
            actual = request.model_dump()
            matched, problems = _case_matches(actual, case)
        except Exception as error:
            actual = None
            matched = False
            problems = [f"{type(error).__name__}: {error}"]

        if matched:
            passed += 1

        results.append(
            {
                "case_id": case.case_id,
                "question": case.question,
                "passed": matched,
                "problems": problems,
                "actual": actual,
            }
        )

        marker = "PASS" if matched else "FAIL"
        print(f"[{marker}] {case.case_id}")
        if problems:
            for problem in problems:
                print(f"  - {problem}")

    total = len(CASES)

    print("\n" + "=" * 72)
    print(f"Parser stress test: {passed}/{total} passed ({passed / total:.1%})")
    print("=" * 72)

    failures = [r for r in results if not r["passed"]]
    if failures:
        print("\nFailure details:")
        print(json.dumps(failures, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
