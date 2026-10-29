import json
from pathlib import Path

import streamlit as st


BASE_DIR = Path(__file__).resolve().parent
OUTPUT_FILE = BASE_DIR / "test_cases.json"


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


def load_cases():
    if OUTPUT_FILE.exists():
        with open(OUTPUT_FILE, "r", encoding="utf-8") as file:
            return json.load(file)

    return []


def save_cases(cases):
    with open(OUTPUT_FILE, "w", encoding="utf-8") as file:
        json.dump(cases, file, indent=2)


st.set_page_config(
    page_title="TigerTrack Evaluation Builder",
    page_icon="🧪",
)

st.title("🧪 TigerTrack Evaluation Builder")

case_id = st.text_input(
    "Case ID",
    placeholder="PREREQ_001"
)

question = st.text_area(
    "Evaluation Question"
)

student_information = st.text_area(
    "Synthetic Student Information",
    placeholder="Leave blank if not needed."
)

program = st.text_input(
    "Program",
    value="Information Systems"
)

catalog_year = st.text_input(
    "Catalog Year",
    placeholder="2023-2024"
)

expected_intent = st.selectbox(
    "Expected Intent",
    INTENTS
)

expected_status = st.selectbox(
    "Expected Status",
    STATUSES
)

ground_truth = st.text_area(
    "Ground-Truth Explanation"
)

source = st.text_input(
    "Official Source"
)

source_pages = st.text_input(
    "Source Page(s)"
)

notes = st.text_area(
    "Evaluation Notes"
)

if st.button("Save Case", use_container_width=True):

    if not case_id or not question or not ground_truth:
        st.warning(
            "Case ID, question, and ground truth are required."
        )

    else:
        case = {
            "case_id": case_id.strip(),
            "question": question.strip(),
            "student_information": (
                student_information.strip()
                if student_information.strip()
                else None
            ),
            "program": program.strip(),
            "catalog_year": (
                catalog_year.strip()
                if catalog_year.strip()
                else None
            ),
            "expected_intent": expected_intent,
            "expected_status": expected_status,
            "ground_truth": ground_truth.strip(),
            "source": source.strip(),
            "source_pages": source_pages.strip(),
            "notes": notes.strip(),
        }

        cases = load_cases()

        if any(
            existing["case_id"] == case["case_id"]
            for existing in cases
        ):
            st.error(
                f"Case ID {case['case_id']} already exists."
            )

        else:
            cases.append(case)
            save_cases(cases)

            st.success(
                f"{case['case_id']} saved successfully."
            )