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
        "HOLDOUT_01_TRANSFER_FORWARD",
        "ccbc gave me credit for csit142, what does towson call that course",
        {
            "intent": "TRANSFER_EQUIVALENCY",
            "transfer_direction": "CCBC_TO_TOWSON",
            "transfer_institution": "CCBC",
            "student_specific": True,
        },
        {
            "source_courses": ["CSIT 142"],
            "transfer_courses": ["CSIT 142"],
        },
    ),
    StressCase(
        "HOLDOUT_02_TRANSFER_COMPARE",
        "i did csit121 at ccbc. is that basically the same thing as itec231 at towson",
        {
            "intent": "TRANSFER_EQUIVALENCY",
            "transfer_direction": "COMPARE",
            "transfer_institution": "CCBC",
            "student_specific": True,
        },
        {
            "source_courses": ["CSIT 121"],
            "target_courses": ["ITEC 231"],
        },
    ),
    StressCase(
        "HOLDOUT_03_TRANSFER_REQUIREMENT",
        "if i bring over csit142 from ccbc will that satisfy my cis211 requirement",
        {
            "intent": "TRANSFER_REQUIREMENT_MATCH",
            "transfer_direction": "COMPARE",
            "transfer_institution": "CCBC",
            "student_specific": True,
        },
        {
            "source_courses": ["CSIT 142"],
            "target_courses": ["CIS 211"],
        },
    ),
    StressCase(
        "HOLDOUT_04_TRANSFER_REVERSE",
        "need cis377 for towson, which ccbc course lines up with it",
        {
            "intent": "TRANSFER_EQUIVALENCY",
            "transfer_direction": "TOWSON_TO_CCBC",
            "transfer_institution": "CCBC",
        },
        {
            "target_courses": ["CIS 377"],
        },
    ),
    StressCase(
        "HOLDOUT_05_MULTI_TRANSFER",
        "already finished csit154 and csit156 at ccbc, what do they come in as together",
        {
            "intent": "TRANSFER_EQUIVALENCY",
            "transfer_direction": "CCBC_TO_TOWSON",
            "transfer_institution": "CCBC",
            "student_specific": True,
        },
        {
            "source_courses": ["CSIT 154", "CSIT 156"],
            "completed_courses": ["CSIT 154", "CSIT 156"],
        },
    ),
    StressCase(
        "HOLDOUT_06_PREREQ_LOOKUP",
        "for cosc237 whats the stuff you have to finish first",
        {
            "intent": "PREREQUISITE_LOOKUP",
        },
        {
            "course_codes": ["COSC 237"],
        },
    ),
    StressCase(
        "HOLDOUT_07_PREREQ_ELIGIBILITY",
        "i passed cosc236 and math273, does that let me enroll in cosc237",
        {
            "intent": "PREREQUISITE_ELIGIBILITY",
            "student_specific": True,
        },
        {
            "completed_courses": ["COSC 236", "MATH 273"],
            "course_codes": ["COSC 236", "MATH 273", "COSC 237"],
        },
    ),
    StressCase(
        "HOLDOUT_08_PREREQ_IN_PROGRESS",
        "currently in cis379. after that clears, what cis classes would its prereq unlock",
        {
            "intent": "PREREQUISITE_ELIGIBILITY",
            "student_specific": True,
        },
        {
            "in_progress_courses": ["CIS 379"],
        },
    ),
    StressCase(
        "HOLDOUT_09_DEGREE_GENERAL",
        "for the systems track what courses are part of the track requirements",
        {
            "intent": "DEGREE_REQUIREMENT_STATUS",
            "track": "Systems",
            "student_specific": False,
        },
    ),
    StressCase(
        "HOLDOUT_10_DEGREE_PERSONAL",
        "im systems on the 2023-24 catalog and ive finished cis328 cosc336 and cosc412. what systems requirements remain",
        {
            "intent": "DEGREE_REQUIREMENT_STATUS",
            "catalog_year": "2023-2024",
            "track": "Systems",
            "student_specific": True,
        },
        {
            "completed_courses": ["CIS 328", "COSC 336", "COSC 412"],
        },
    ),
    StressCase(
        "HOLDOUT_11_CATALOG_COMPARE",
        "compare the data analytics track in 2022-23 against 2026-27",
        {
            "intent": "DEGREE_REQUIREMENT_STATUS",
            "catalog_year": "2022-2023",
            "comparison_catalog_year": "2026-2027",
            "track": "Data Analytics",
        },
    ),
    StressCase(
        "HOLDOUT_12_CURRENT_CATALOG",
        "under the latest catalog whats required for the interface design track",
        {
            "intent": "DEGREE_REQUIREMENT_STATUS",
            "catalog_year": "2026-2027",
            "track": "Interface Design",
        },
    ),
    StressCase(
        "HOLDOUT_13_POLICY",
        "what does towson say about repeating a course",
        {
            "intent": "POLICY_INFORMATION",
        },
    ),
    StressCase(
        "HOLDOUT_14_ADVISOR_DROP",
        "im doing terrible in cis334, would you tell me to withdraw",
        {
            "intent": "ADVISOR_REQUIRED",
            "asks_for_recommendation": True,
            "student_specific": True,
        },
        {
            "course_codes": ["CIS 334"],
        },
    ),
    StressCase(
        "HOLDOUT_15_ADVISOR_MAJOR_SWITCH",
        "is switching from information systems to computer science the smarter move for me",
        {
            "intent": "ADVISOR_REQUIRED",
            "asks_for_recommendation": True,
        },
    ),
    StressCase(
        "HOLDOUT_16_OUT_OF_SCOPE_PROFESSOR",
        "who's the easiest professor for cosc237",
        {
            "intent": "OUT_OF_SCOPE",
        },
        {
            "course_codes": ["COSC 237"],
        },
    ),
    StressCase(
        "HOLDOUT_17_OUT_OF_SCOPE_HOUSING",
        "does towson guarantee dorm housing for transfer students",
        {
            "intent": "OUT_OF_SCOPE",
        },
    ),
    StressCase(
        "HOLDOUT_18_NAMED_COURSE_TRANSFER",
        "which ccbc class would transfer back as calculus 1 at towson",
        {
            "intent": "TRANSFER_EQUIVALENCY",
            "transfer_direction": "TOWSON_TO_CCBC",
            "transfer_institution": "CCBC",
        },
        {
            "named_course_mentions": ["Calculus 1"],
        },
    ),
    StressCase(
        "HOLDOUT_19_MESSY_TYPOS",
        "i finised cis379 n im takin cis458 now, what courses could i qualify for after",
        {
            "intent": "PREREQUISITE_ELIGIBILITY",
            "student_specific": True,
        },
        {
            "completed_courses": ["CIS 379"],
            "in_progress_courses": ["CIS 458"],
        },
    ),
    StressCase(
        "HOLDOUT_20_MIXED_ORDER",
        "towson cis211 is what i need. i already have csit142 from ccbc. does mine count",
        {
            "intent": "TRANSFER_REQUIREMENT_MATCH",
            "transfer_direction": "COMPARE",
            "transfer_institution": "CCBC",
            "student_specific": True,
        },
        {
            "source_courses": ["CSIT 142"],
            "target_courses": ["CIS 211"],
            "completed_courses": ["CSIT 142"],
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
    print(f"Parser holdout test: {passed}/{total} passed ({passed / total:.1%})")
    print("=" * 72)

    failures = [r for r in results if not r["passed"]]
    if failures:
        print("\nFailure details:")
        print(json.dumps(failures, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
