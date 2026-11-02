import json
from pathlib import Path

import streamlit as st


# ---------------------------------------------------------
# File setup
# ---------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "test_cases.json"


# ---------------------------------------------------------
# Standard evaluation labels
# ---------------------------------------------------------

INTENTS = [
    "PREREQUISITE_LOOKUP",
    "PREREQUISITE_ELIGIBILITY",
    "DEGREE_REQUIREMENT_STATUS",
    "TRANSFER_EQUIVALENCY",
    "TRANSFER_REQUIREMENT_MATCH",
    "POLICY_INFORMATION",
    "ADVISOR_REQUIRED",
    "OUT_OF_SCOPE",
]


STATUSES = [
    "SATISFIED",
    "NOT_SATISFIED",
    "REMAINING",
    "EQUIVALENT_FOUND",
    "ELECTIVE_CREDIT",
    "NOT_EVALUATED",
    "REQUIRES_OFFICIAL_REVIEW",
    "INSUFFICIENT_INFORMATION",
    "ADVISOR_REQUIRED",
    "OUT_OF_SCOPE",
]


# ---------------------------------------------------------
# Helper functions
# ---------------------------------------------------------

def load_cases():
    """Load evaluation cases from JSON."""

    if not DATA_FILE.exists():
        return []

    try:
        with open(DATA_FILE, "r", encoding="utf-8") as file:
            return json.load(file)

    except json.JSONDecodeError:
        return []


def save_cases(cases):
    """Save evaluation cases to JSON."""

    with open(DATA_FILE, "w", encoding="utf-8") as file:
        json.dump(cases, file, indent=2)


def parse_course_list(text):
    """
    Convert multiline course input into a list.

    Example:
    CIS 211
    MATH 263
    COSC 236

    becomes:
    ["CIS 211", "MATH 263", "COSC 236"]
    """

    return [
        course.strip()
        for course in text.splitlines()
        if course.strip()
    ]


def case_id_exists(cases, case_id):
    """Check whether a case ID already exists."""

    return any(
        case.get("case_id") == case_id
        for case in cases
    )


# ---------------------------------------------------------
# Streamlit page
# ---------------------------------------------------------

st.set_page_config(
    page_title="TigerTrack Evaluation Builder",
    page_icon="🧪",
    layout="wide",
)

st.title("🧪 TigerTrack Evaluation Dataset Builder")

st.caption(
    "Create synthetic evaluation cases and store them "
    "in test_cases.json."
)


# ---------------------------------------------------------
# Evaluation case form
# ---------------------------------------------------------

with st.form("evaluation_case_form"):

    st.subheader("Case Information")

    col1, col2 = st.columns(2)

    with col1:
        case_id = st.text_input(
            "Case ID",
            placeholder="DEGREE_001",
        )

        program = st.text_input(
            "Program",
            value="Information Systems",
        )

    with col2:
        catalog_year = st.text_input(
            "Catalog Year",
            placeholder="2023-2024",
        )

        case_category = st.selectbox(
            "Case Category",
            [
                "Prerequisite",
                "Degree Requirement",
                "Transfer",
                "Policy",
                "Advisor Routing",
                "Other",
            ],
        )

    question = st.text_area(
        "Student Question",
        placeholder=(
            "Example: Based on the courses I completed, "
            "which Information Systems requirements remain?"
        ),
        height=100,
    )

    st.divider()

    st.subheader("Synthetic Student Record")

    st.caption(
        "Enter one course per line. "
        "Leave fields blank when they are not needed."
    )

    col1, col2 = st.columns(2)

    with col1:
        completed_courses_text = st.text_area(
            "Completed Courses",
            placeholder=(
                "CIS 211\n"
                "CIS 334\n"
                "MATH 263"
            ),
            height=150,
        )

    with col2:
        in_progress_courses_text = st.text_area(
            "In-Progress Courses",
            placeholder=(
                "CIS 377\n"
                "CIS 435"
            ),
            height=150,
        )

    transfer_institution = st.text_input(
        "Transfer Institution (optional)",
        placeholder="Community College of Baltimore County",
    )

    transfer_courses_text = st.text_area(
        "Transfer Courses (optional)",
        placeholder=(
            "CMSC 201\n"
            "MATH 163"
        ),
        height=100,
    )

    st.divider()

    st.subheader("Ground Truth")

    col1, col2 = st.columns(2)

    with col1:
        expected_intent = st.selectbox(
            "Expected Intent",
            INTENTS,
        )

    with col2:
        expected_status = st.selectbox(
            "Expected Status",
            STATUSES,
        )

    satisfied_requirements_text = st.text_area(
        "Expected Satisfied Requirements",
        placeholder="One requirement per line",
        height=100,
    )

    remaining_requirements_text = st.text_area(
        "Expected Remaining Requirements",
        placeholder="One requirement per line",
        height=100,
    )

    missing_prerequisites_text = st.text_area(
        "Expected Missing Prerequisites",
        placeholder="One prerequisite per line",
        height=100,
    )

    ground_truth_explanation = st.text_area(
        "Ground-Truth Explanation",
        placeholder=(
            "Explain why this is the correct result "
            "according to the official Towson source."
        ),
        height=130,
    )

    st.divider()

    st.subheader("Official Source")

    source_title = st.text_input(
        "Source Title",
        placeholder=(
            "Towson University 2023-2024 "
            "Undergraduate Catalog"
        ),
    )

    source_pages = st.text_input(
        "Source Page(s)",
        placeholder="312-314",
    )

    source_url = st.text_input(
        "Source URL (optional)",
        placeholder="https://...",
    )

    notes = st.text_area(
        "Internal Notes (optional)",
        placeholder=(
            "Anything useful for the team while "
            "reviewing this evaluation case."
        ),
        height=80,
    )

    submitted = st.form_submit_button(
        "Save Evaluation Case",
        use_container_width=True,
    )


# ---------------------------------------------------------
# Save submitted case
# ---------------------------------------------------------

if submitted:

    if not case_id.strip():
        st.error("Case ID is required.")

    elif not question.strip():
        st.error("Student question is required.")

    elif not ground_truth_explanation.strip():
        st.error("Ground-truth explanation is required.")

    elif not source_title.strip():
        st.error("An official source is required.")

    else:

        cases = load_cases()

        normalized_case_id = case_id.strip().upper()

        if case_id_exists(cases, normalized_case_id):

            st.error(
                f"A case with ID "
                f"{normalized_case_id} already exists."
            )

        else:

            new_case = {
                "case_id": normalized_case_id,
                "category": case_category,
                "program": (
                    program.strip()
                    if program.strip()
                    else None
                ),
                "catalog_year": (
                    catalog_year.strip()
                    if catalog_year.strip()
                    else None
                ),
                "question": question.strip(),

                "student_record": {
                    "completed_courses":
                        parse_course_list(
                            completed_courses_text
                        ),

                    "in_progress_courses":
                        parse_course_list(
                            in_progress_courses_text
                        ),

                    "transfer_institution": (
                        transfer_institution.strip()
                        if transfer_institution.strip()
                        else None
                    ),

                    "transfer_courses":
                        parse_course_list(
                            transfer_courses_text
                        ),
                },

                "ground_truth": {
                    "expected_intent":
                        expected_intent,

                    "expected_status":
                        expected_status,

                    "satisfied_requirements":
                        parse_course_list(
                            satisfied_requirements_text
                        ),

                    "remaining_requirements":
                        parse_course_list(
                            remaining_requirements_text
                        ),

                    "missing_prerequisites":
                        parse_course_list(
                            missing_prerequisites_text
                        ),

                    "explanation":
                        ground_truth_explanation.strip(),
                },

                "source": {
                    "title":
                        source_title.strip(),

                    "pages": (
                        source_pages.strip()
                        if source_pages.strip()
                        else None
                    ),

                    "url": (
                        source_url.strip()
                        if source_url.strip()
                        else None
                    ),
                },

                "notes": (
                    notes.strip()
                    if notes.strip()
                    else None
                ),
            }

            cases.append(new_case)
            save_cases(cases)

            st.success(
                f"{normalized_case_id} saved successfully."
            )


# ---------------------------------------------------------
# Existing cases
# ---------------------------------------------------------

st.divider()

st.subheader("Existing Evaluation Cases")

cases = load_cases()

if not cases:

    st.info("No evaluation cases have been created yet.")

else:

    st.write(
        f"**Total cases: {len(cases)}**"
    )

    for index, case in enumerate(cases):

        with st.expander(
            f"{case['case_id']} — "
            f"{case['category']}"
        ):

            st.write(
                f"**Program:** "
                f"{case.get('program')}"
            )

            st.write(
                f"**Catalog Year:** "
                f"{case.get('catalog_year')}"
            )

            st.write(
                f"**Question:** "
                f"{case.get('question')}"
            )

            st.write(
                "**Expected Intent:** "
                f"{case['ground_truth']['expected_intent']}"
            )

            st.write(
                "**Expected Status:** "
                f"{case['ground_truth']['expected_status']}"
            )

            st.write(
                "**Ground Truth:** "
                f"{case['ground_truth']['explanation']}"
            )

            st.json(case)

            if st.button(
                "Delete Case",
                key=f"delete_{index}",
            ):

                updated_cases = [
                    existing_case
                    for existing_case in cases
                    if existing_case["case_id"]
                    != case["case_id"]
                ]

                save_cases(updated_cases)

                st.rerun()