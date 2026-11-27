import json
from pathlib import Path

import streamlit as st


# ---------------------------------------------------------
# File setup
# ---------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "datasets" / "test_cases.json"


# ---------------------------------------------------------
# Standard evaluation labels
# ---------------------------------------------------------

CURRENT_CATALOG_YEAR = "2026-2027"

SUPPORTED_CATALOG_YEARS = [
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
]

CATALOG_OPTIONS = ["Not Applicable"] + SUPPORTED_CATALOG_YEARS

CASE_CATEGORIES = [
    "Prerequisite",
    "Degree Requirement",
    "Transfer",
    "Catalog Handling",
    "Policy",
    "Unanswerable / Ambiguous",
]

INTENTS_BY_CATEGORY = {
    "Prerequisite": [
        "PREREQUISITE_LOOKUP",
        "PREREQUISITE_ELIGIBILITY",
    ],
    "Degree Requirement": [
        "DEGREE_REQUIREMENT_STATUS",
    ],
    "Transfer": [
        "TRANSFER_EQUIVALENCY",
        "TRANSFER_REQUIREMENT_MATCH",
    ],
    "Catalog Handling": [
        "DEGREE_REQUIREMENT_STATUS",
        "POLICY_INFORMATION",
    ],
    "Policy": [
        "POLICY_INFORMATION",
    ],
    "Unanswerable / Ambiguous": [
        "PREREQUISITE_ELIGIBILITY",
        "DEGREE_REQUIREMENT_STATUS",
        "ADVISOR_REQUIRED",
        "OUT_OF_SCOPE",
    ],
}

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

DEFAULT_STATUS_BY_INTENT = {
    "PREREQUISITE_LOOKUP": "NOT_EVALUATED",
    "PREREQUISITE_ELIGIBILITY": "SATISFIED",
    "DEGREE_REQUIREMENT_STATUS": "REMAINING",
    "TRANSFER_EQUIVALENCY": "EQUIVALENT_FOUND",
    "TRANSFER_REQUIREMENT_MATCH": "SATISFIED",
    "POLICY_INFORMATION": "NOT_EVALUATED",
    "ADVISOR_REQUIRED": "ADVISOR_REQUIRED",
    "OUT_OF_SCOPE": "OUT_OF_SCOPE",
}

SOURCE_LOCATION_TYPES = ["Rows", "Pages", "Section", "Other"]

EDITOR_WIDGET_KEYS = [
    "case_id_input",
    "case_category_select",
    "expected_intent_select",
    "program_input",
    "expected_status_select",
    "catalog_year_select",
    "comparison_catalog_year_select",
    "question_input",
    "completed_courses_input",
    "in_progress_courses_input",
    "uses_ccbc_transfer_checkbox",
    "transfer_courses_input",
    "expected_prerequisites_input",
    "expected_equivalencies_input",
    "satisfied_requirements_input",
    "remaining_requirements_input",
    "missing_prerequisites_input",
    "catalog_findings_input",
    "ground_truth_explanation_input",
    "source_title_input",
    "source_location_type_radio",
    "source_location_input",
    "source_url_input",
    "notes_input",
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
            data = json.load(file)
            return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def save_cases(cases):
    """Save evaluation cases to JSON."""

    with open(DATA_FILE, "w", encoding="utf-8") as file:
        json.dump(cases, file, indent=2)


def parse_list(text):
    """Convert multiline input into a clean list."""

    return [
        item.strip()
        for item in text.splitlines()
        if item.strip()
    ]


def list_to_text(items):
    """Convert a saved list back into multiline editor text."""

    if not items:
        return ""
    return "\n".join(str(item) for item in items)


def normalize_catalog_year(selected_year):
    """Convert the UI's Not Applicable value to None."""

    if selected_year == "Not Applicable":
        return None
    return selected_year


def display_value(value):
    """Display empty values cleanly in the existing-cases section."""

    return value if value not in (None, "", []) else "Not Applicable"


def find_case(cases, case_id):
    """Return the saved case with the requested ID."""

    for case in cases:
        if case.get("case_id") == case_id:
            return case
    return None


def case_id_exists(cases, case_id, exclude_case_id=None):
    """Check whether a case ID already exists, optionally ignoring one case."""

    return any(
        case.get("case_id") == case_id
        and case.get("case_id") != exclude_case_id
        for case in cases
    )


def default_source_location_type(case_category, expected_intent):
    """Choose the most likely source-location type for the case."""

    if expected_intent in {
        "TRANSFER_EQUIVALENCY",
        "TRANSFER_REQUIREMENT_MATCH",
    }:
        return "Rows"

    if case_category in {
        "Prerequisite",
        "Degree Requirement",
        "Catalog Handling",
        "Policy",
    }:
        return "Pages"

    return "Pages"


def source_location_ui(location_type):
    """Return the label, placeholder, and help text for a source location."""

    options = {
        "Rows": (
            "Source Row(s)",
            "384, 403, 405",
            "Use spreadsheet row numbers.",
        ),
        "Pages": (
            "Source Page(s)",
            "361-363",
            "Use catalog or PDF page numbers.",
        ),
        "Section": (
            "Source Section",
            "Catalog Selection",
            "Use a named section when page or row numbers are not the clearest locator.",
        ),
        "Other": (
            "Source Location",
            "Worksheet: Transfer Equivalencies, record 384",
            "Use this when the source cannot be identified cleanly by page, row, or section.",
        ),
    }

    return options[location_type]


def clear_editor_state():
    """Remove all widget values associated with the case editor."""

    for key in EDITOR_WIDGET_KEYS:
        st.session_state.pop(key, None)
    st.session_state.pop("editing_case_id", None)


def category_for_editor(saved_category):
    """Map older category labels into the current builder taxonomy."""

    if saved_category in CASE_CATEGORIES:
        return saved_category
    if saved_category in {"Advisor Routing", "Other"}:
        return "Unanswerable / Ambiguous"
    return "Unanswerable / Ambiguous"


def load_case_into_editor(case):
    """Populate editor session state from a saved evaluation case."""

    clear_editor_state()

    category = category_for_editor(case.get("category"))
    ground_truth = case.get("ground_truth", {})
    student_record = case.get("student_record", {})
    source = case.get("source", {})

    expected_intent = ground_truth.get("expected_intent")
    allowed_intents = INTENTS_BY_CATEGORY[category]
    if expected_intent not in allowed_intents:
        expected_intent = allowed_intents[0]

    expected_status = ground_truth.get("expected_status")
    if expected_status not in STATUSES:
        expected_status = DEFAULT_STATUS_BY_INTENT.get(
            expected_intent,
            "NOT_EVALUATED",
        )

    source_location_type = source.get("location_type")
    if source_location_type:
        source_location_type = str(source_location_type).title()
    if source_location_type not in SOURCE_LOCATION_TYPES:
        source_location_type = (
            "Pages"
            if source.get("pages")
            else default_source_location_type(category, expected_intent)
        )

    source_location = source.get("location") or source.get("pages") or ""

    st.session_state["case_id_input"] = case.get("case_id", "")
    st.session_state["case_category_select"] = category
    st.session_state["expected_intent_select"] = expected_intent
    st.session_state["program_input"] = case.get("program") or "Information Systems"
    st.session_state["expected_status_select"] = expected_status
    st.session_state["catalog_year_select"] = (
        case.get("catalog_year") or "Not Applicable"
    )
    st.session_state["comparison_catalog_year_select"] = (
        case.get("comparison_catalog_year") or "Not Applicable"
    )
    st.session_state["question_input"] = case.get("question") or ""

    st.session_state["completed_courses_input"] = list_to_text(
        student_record.get("completed_courses")
    )
    st.session_state["in_progress_courses_input"] = list_to_text(
        student_record.get("in_progress_courses")
    )
    st.session_state["uses_ccbc_transfer_checkbox"] = (
        student_record.get("transfer_institution") == "CCBC"
        or category == "Transfer"
    )
    st.session_state["transfer_courses_input"] = list_to_text(
        student_record.get("transfer_courses")
    )

    st.session_state["expected_prerequisites_input"] = list_to_text(
        ground_truth.get("expected_prerequisites")
    )
    st.session_state["expected_equivalencies_input"] = list_to_text(
        ground_truth.get("expected_equivalencies")
    )
    st.session_state["satisfied_requirements_input"] = list_to_text(
        ground_truth.get("satisfied_requirements")
    )
    st.session_state["remaining_requirements_input"] = list_to_text(
        ground_truth.get("remaining_requirements")
    )
    st.session_state["missing_prerequisites_input"] = list_to_text(
        ground_truth.get("missing_prerequisites")
    )
    st.session_state["catalog_findings_input"] = list_to_text(
        ground_truth.get("catalog_findings")
    )
    st.session_state["ground_truth_explanation_input"] = (
        ground_truth.get("explanation") or ""
    )

    st.session_state["source_title_input"] = source.get("title") or ""
    st.session_state["source_location_type_radio"] = source_location_type
    st.session_state["source_location_input"] = source_location
    st.session_state["source_url_input"] = source.get("url") or ""
    st.session_state["notes_input"] = case.get("notes") or ""
    st.session_state["editing_case_id"] = case.get("case_id")


def on_category_change():
    """Reset dependent selections when the case category changes."""

    category = st.session_state.get(
        "case_category_select",
        CASE_CATEGORIES[0],
    )
    intent = INTENTS_BY_CATEGORY[category][0]
    st.session_state["expected_intent_select"] = intent
    st.session_state["expected_status_select"] = (
        DEFAULT_STATUS_BY_INTENT.get(intent, "NOT_EVALUATED")
    )
    st.session_state["source_location_type_radio"] = (
        default_source_location_type(category, intent)
    )
    st.session_state.pop("source_title_input", None)
    st.session_state.pop("source_location_input", None)


def on_intent_change():
    """Reset intent-dependent defaults when the intent changes."""

    category = st.session_state.get(
        "case_category_select",
        CASE_CATEGORIES[0],
    )
    intent = st.session_state.get(
        "expected_intent_select",
        INTENTS_BY_CATEGORY[category][0],
    )
    st.session_state["expected_status_select"] = (
        DEFAULT_STATUS_BY_INTENT.get(intent, "NOT_EVALUATED")
    )
    st.session_state["source_location_type_radio"] = (
        default_source_location_type(category, intent)
    )
    st.session_state.pop("source_title_input", None)
    st.session_state.pop("source_location_input", None)


def on_catalog_year_change():
    """Refresh the default catalog source title after a year change."""

    st.session_state.pop("source_title_input", None)


# ---------------------------------------------------------
# Streamlit page and edit-state handling
# ---------------------------------------------------------

st.set_page_config(
    page_title="TigerTrack Evaluation Builder",
    page_icon="🧪",
    layout="wide",
)

if st.session_state.pop("reset_editor", False):
    clear_editor_state()

pending_edit_case_id = st.session_state.pop(
    "pending_edit_case_id",
    None,
)
if pending_edit_case_id:
    pending_case = find_case(load_cases(), pending_edit_case_id)
    if pending_case:
        load_case_into_editor(pending_case)
    else:
        st.session_state["flash_message"] = (
            f"Could not find {pending_edit_case_id} to edit."
        )

st.title("🧪 TigerTrack Evaluation Dataset Builder")
st.caption(
    "Create and review synthetic evaluation cases for TigerTrack. "
    "Cases are stored in test_cases.json."
)

flash_message = st.session_state.pop("flash_message", None)
if flash_message:
    st.success(flash_message)

editing_case_id = st.session_state.get("editing_case_id")
if editing_case_id:
    st.info(
        f"Editing **{editing_case_id}**. Make your changes and choose "
        "**Update Evaluation Case**."
    )


# ---------------------------------------------------------
# Case information
# ---------------------------------------------------------

st.subheader("Case Information")

setup_col1, setup_col2 = st.columns(2)

with setup_col1:
    case_id = st.text_input(
        "Case ID",
        placeholder="TRANSFER_001",
        key="case_id_input",
    )

    case_category = st.selectbox(
        "Case Category",
        CASE_CATEGORIES,
        key="case_category_select",
        on_change=on_category_change,
    )

    intent_options = INTENTS_BY_CATEGORY[case_category]
    if st.session_state.get("expected_intent_select") not in intent_options:
        st.session_state["expected_intent_select"] = intent_options[0]

    expected_intent = st.selectbox(
        "Expected Intent",
        intent_options,
        key="expected_intent_select",
        on_change=on_intent_change,
        help=(
            "Intent choices are limited to those that make sense for the "
            "selected case category."
        ),
    )

with setup_col2:
    if "program_input" not in st.session_state:
        st.session_state["program_input"] = "Information Systems"

    program = st.text_input(
        "Program",
        key="program_input",
    )

    if st.session_state.get("expected_status_select") not in STATUSES:
        st.session_state["expected_status_select"] = (
            DEFAULT_STATUS_BY_INTENT.get(
                expected_intent,
                "NOT_EVALUATED",
            )
        )

    expected_status = st.selectbox(
        "Expected Status",
        STATUSES,
        key="expected_status_select",
    )

    catalog_year_selection = "Not Applicable"
    comparison_catalog_year_selection = "Not Applicable"

    if case_category == "Prerequisite":
        catalog_year_selection = CURRENT_CATALOG_YEAR
        st.text_input(
            "Catalog Year",
            value=CURRENT_CATALOG_YEAR,
            disabled=True,
            help=(
                "Prerequisites use the current catalog because students "
                "register for current courses."
            ),
            key="fixed_prerequisite_catalog",
        )

    elif case_category == "Degree Requirement":
        current_value = st.session_state.get(
            "catalog_year_select",
            CURRENT_CATALOG_YEAR,
        )
        if current_value not in SUPPORTED_CATALOG_YEARS:
            st.session_state["catalog_year_select"] = CURRENT_CATALOG_YEAR
        catalog_year_selection = st.selectbox(
            "Student Catalog Year",
            SUPPORTED_CATALOG_YEARS,
            key="catalog_year_select",
            on_change=on_catalog_year_change,
            help=(
                "Degree requirements are evaluated using the student's "
                "assigned catalog year."
            ),
        )

    elif case_category == "Transfer":
        if expected_intent == "TRANSFER_EQUIVALENCY":
            catalog_year_selection = "Not Applicable"
            st.text_input(
                "Catalog Year",
                value="Not Applicable",
                disabled=True,
                help=(
                    "Pure CCBC-to-Towson equivalency lookups do not depend "
                    "on a Towson catalog year."
                ),
                key="fixed_transfer_catalog",
            )
        else:
            current_value = st.session_state.get(
                "catalog_year_select",
                CURRENT_CATALOG_YEAR,
            )
            if current_value not in SUPPORTED_CATALOG_YEARS:
                st.session_state["catalog_year_select"] = CURRENT_CATALOG_YEAR
            catalog_year_selection = st.selectbox(
                "Student Catalog Year",
                SUPPORTED_CATALOG_YEARS,
                key="catalog_year_select",
                on_change=on_catalog_year_change,
                help=(
                    "A transfer requirement match must be checked against "
                    "the student's degree catalog."
                ),
            )

    elif case_category == "Catalog Handling":
        current_value = st.session_state.get(
            "catalog_year_select",
            SUPPORTED_CATALOG_YEARS[0],
        )
        if current_value not in SUPPORTED_CATALOG_YEARS:
            st.session_state["catalog_year_select"] = SUPPORTED_CATALOG_YEARS[0]
        catalog_year_selection = st.selectbox(
            "Primary Catalog Year",
            SUPPORTED_CATALOG_YEARS,
            key="catalog_year_select",
            on_change=on_catalog_year_change,
            help="The catalog year that the question is primarily about.",
        )

        comparison_value = st.session_state.get(
            "comparison_catalog_year_select",
            "Not Applicable",
        )
        if comparison_value not in CATALOG_OPTIONS:
            st.session_state["comparison_catalog_year_select"] = "Not Applicable"
        comparison_catalog_year_selection = st.selectbox(
            "Comparison Catalog Year (optional)",
            CATALOG_OPTIONS,
            key="comparison_catalog_year_select",
            help=(
                "Use this only when the case compares requirements or "
                "policies across two catalog years."
            ),
        )

    elif case_category == "Policy":
        catalog_year_selection = CURRENT_CATALOG_YEAR
        st.text_input(
            "Catalog Year",
            value=CURRENT_CATALOG_YEAR,
            disabled=True,
            help="TigerTrack's policy corpus uses the current catalog.",
            key="fixed_policy_catalog",
        )

    else:
        if expected_intent == "PREREQUISITE_ELIGIBILITY":
            catalog_year_selection = CURRENT_CATALOG_YEAR
            st.text_input(
                "Catalog Year",
                value=CURRENT_CATALOG_YEAR,
                disabled=True,
                help=(
                    "Ambiguous prerequisite cases still use the current "
                    "course catalog."
                ),
                key="fixed_ambiguous_prerequisite_catalog",
            )
        elif expected_intent == "DEGREE_REQUIREMENT_STATUS":
            current_value = st.session_state.get(
                "catalog_year_select",
                CURRENT_CATALOG_YEAR,
            )
            if current_value not in SUPPORTED_CATALOG_YEARS:
                st.session_state["catalog_year_select"] = CURRENT_CATALOG_YEAR
            catalog_year_selection = st.selectbox(
                "Student Catalog Year",
                SUPPORTED_CATALOG_YEARS,
                key="catalog_year_select",
                on_change=on_catalog_year_change,
                help=(
                    "Degree-related ambiguous cases still need the student's "
                    "assigned catalog year."
                ),
            )
        else:
            current_value = st.session_state.get(
                "catalog_year_select",
                "Not Applicable",
            )
            if current_value not in CATALOG_OPTIONS:
                st.session_state["catalog_year_select"] = "Not Applicable"
            catalog_year_selection = st.selectbox(
                "Catalog Year",
                CATALOG_OPTIONS,
                key="catalog_year_select",
                on_change=on_catalog_year_change,
                help="Choose a year only when the case depends on a catalog.",
            )

question = st.text_area(
    "Student Question",
    placeholder="Enter the exact question that TigerTrack will be evaluated on.",
    height=100,
    key="question_input",
)


# ---------------------------------------------------------
# Synthetic student record
# ---------------------------------------------------------

needs_coursework = expected_intent in {
    "PREREQUISITE_ELIGIBILITY",
    "DEGREE_REQUIREMENT_STATUS",
    "TRANSFER_REQUIREMENT_MATCH",
}

uses_ccbc_transfer = False
transfer_courses_text = ""
completed_courses_text = ""
in_progress_courses_text = ""

if needs_coursework or case_category == "Transfer":
    st.divider()
    st.subheader("Synthetic Student Record")

    if needs_coursework:
        st.caption(
            "Use synthetic coursework only. Enter one course per line and "
            "leave fields blank when they are not needed."
        )

        record_col1, record_col2 = st.columns(2)

        with record_col1:
            completed_courses_text = st.text_area(
                "Completed Courses",
                placeholder="CIS 211\nCIS 334\nMATH 263",
                height=130,
                key="completed_courses_input",
            )

        with record_col2:
            in_progress_courses_text = st.text_area(
                "In-Progress Courses",
                placeholder="CIS 377\nCIS 435",
                height=130,
                key="in_progress_courses_input",
            )

    if case_category == "Transfer":
        if "uses_ccbc_transfer_checkbox" not in st.session_state:
            st.session_state["uses_ccbc_transfer_checkbox"] = True

        uses_ccbc_transfer = st.checkbox(
            "This case uses CCBC transfer data",
            key="uses_ccbc_transfer_checkbox",
            help=(
                "TigerTrack supports one transfer institution for this project: "
                "Community College of Baltimore County (CCBC)."
            ),
        )

        if uses_ccbc_transfer:
            transfer_courses_text = st.text_area(
                "CCBC Transfer Courses (optional)",
                placeholder="CSIT 142\nMATH 253",
                height=100,
                key="transfer_courses_input",
                help=(
                    "Use this only when the evaluation question refers to "
                    "specific courses in a synthetic student's record."
                ),
            )


# ---------------------------------------------------------
# Ground truth
# ---------------------------------------------------------

st.divider()
st.subheader("Ground Truth")
st.caption("Only fields relevant to the selected case type are shown.")

expected_prerequisites_text = ""
expected_equivalencies_text = ""
satisfied_requirements_text = ""
remaining_requirements_text = ""
missing_prerequisites_text = ""
catalog_findings_text = ""

if expected_intent == "PREREQUISITE_LOOKUP":
    expected_prerequisites_text = st.text_area(
        "Expected Prerequisites",
        placeholder="One prerequisite or prerequisite rule per line",
        height=100,
        key="expected_prerequisites_input",
    )

elif expected_intent == "PREREQUISITE_ELIGIBILITY":
    expected_prerequisites_text = st.text_area(
        "Expected Prerequisites",
        placeholder="List the prerequisite rules that apply",
        height=90,
        key="expected_prerequisites_input",
    )
    missing_prerequisites_text = st.text_area(
        "Expected Missing Prerequisites",
        placeholder=(
            "Leave blank if the synthetic student satisfies all prerequisites"
        ),
        height=90,
        key="missing_prerequisites_input",
    )

elif expected_intent == "TRANSFER_EQUIVALENCY":
    expected_equivalencies_text = st.text_area(
        "Expected Transfer Equivalencies",
        placeholder=(
            "One mapping per line, for example:\n"
            "CSIT 142 -> CIS 211"
        ),
        height=110,
        key="expected_equivalencies_input",
    )

elif expected_intent == "TRANSFER_REQUIREMENT_MATCH":
    expected_equivalencies_text = st.text_area(
        "Expected Transfer Equivalencies",
        placeholder="CSIT 142 -> CIS 211",
        height=90,
        key="expected_equivalencies_input",
    )
    satisfied_requirements_text = st.text_area(
        "Expected Satisfied Requirements",
        placeholder="One satisfied degree/Core requirement per line",
        height=90,
        key="satisfied_requirements_input",
    )
    remaining_requirements_text = st.text_area(
        "Expected Remaining Requirements",
        placeholder="One remaining requirement per line",
        height=90,
        key="remaining_requirements_input",
    )

elif case_category == "Catalog Handling":
    catalog_findings_text = st.text_area(
        "Expected Catalog Findings / Differences",
        placeholder=(
            "One expected finding per line, for example:\n"
            "2021-2022 Data Analytics requires ITEC 336\n"
            "2026-2027 Data Analytics and AI requires CIS 368 instead"
        ),
        height=120,
        key="catalog_findings_input",
    )

elif expected_intent == "DEGREE_REQUIREMENT_STATUS":
    satisfied_requirements_text = st.text_area(
        "Expected Satisfied Requirements",
        placeholder="One requirement per line",
        height=100,
        key="satisfied_requirements_input",
    )
    remaining_requirements_text = st.text_area(
        "Expected Remaining Requirements",
        placeholder="One requirement per line",
        height=100,
        key="remaining_requirements_input",
    )

ground_truth_explanation = st.text_area(
    "Ground-Truth Explanation",
    placeholder=(
        "Explain the correct result and why it is correct according to the "
        "official source or evaluation rule."
    ),
    height=130,
    key="ground_truth_explanation_input",
)


# ---------------------------------------------------------
# Official source
# ---------------------------------------------------------

st.divider()
st.subheader("Official Source")
st.caption(
    "TigerTrack uses spreadsheet rows for transfer-equivalency evidence and "
    "catalog/PDF pages for most catalog-based evidence. The suggested type "
    "is selected automatically, but you can override it."
)

source_title_default = (
    "CCBC Transfer Equivalency Spreadsheet"
    if case_category == "Transfer"
    else (
        f"Towson University {catalog_year_selection} Undergraduate Catalog"
        if catalog_year_selection in SUPPORTED_CATALOG_YEARS
        else "Towson University Undergraduate Catalog"
    )
)

if "source_title_input" not in st.session_state:
    st.session_state["source_title_input"] = source_title_default

source_title = st.text_input(
    "Source Title",
    key="source_title_input",
)

default_location_type = default_source_location_type(
    case_category,
    expected_intent,
)
if st.session_state.get("source_location_type_radio") not in SOURCE_LOCATION_TYPES:
    st.session_state["source_location_type_radio"] = default_location_type

source_location_type = st.radio(
    "Source Location Type",
    SOURCE_LOCATION_TYPES,
    key="source_location_type_radio",
    horizontal=True,
    help=(
        "The builder chooses the most likely source type automatically. "
        "Change it only when the case uses a different kind of source location."
    ),
)

source_location_label, source_location_placeholder, source_location_help = (
    source_location_ui(source_location_type)
)

source_location = st.text_input(
    source_location_label,
    placeholder=source_location_placeholder,
    help=source_location_help,
    key="source_location_input",
)

source_url = st.text_input(
    "Source URL (optional)",
    placeholder="https://...",
    key="source_url_input",
)

notes = st.text_area(
    "Internal Notes (optional)",
    placeholder=(
        "Record exceptions, caveats, scoring notes, or anything else useful "
        "during review."
    ),
    height=90,
    key="notes_input",
)


# ---------------------------------------------------------
# Save/update case
# ---------------------------------------------------------

if editing_case_id:
    save_col, cancel_col = st.columns([4, 1])
    with save_col:
        submitted = st.button(
            "Update Evaluation Case",
            type="primary",
            use_container_width=True,
        )
    with cancel_col:
        cancel_edit = st.button(
            "Cancel Edit",
            use_container_width=True,
        )

    if cancel_edit:
        st.session_state["reset_editor"] = True
        st.session_state["flash_message"] = (
            f"Editing cancelled for {editing_case_id}."
        )
        st.rerun()
else:
    submitted = st.button(
        "Save Evaluation Case",
        type="primary",
        use_container_width=True,
    )

if submitted:
    catalog_year = normalize_catalog_year(catalog_year_selection)
    comparison_catalog_year = normalize_catalog_year(
        comparison_catalog_year_selection
    )

    transfer_courses = parse_list(transfer_courses_text)
    normalized_case_id = case_id.strip().upper()
    validation_error = None

    if not normalized_case_id:
        validation_error = "Case ID is required."
    elif not question.strip():
        validation_error = "Student question is required."
    elif case_category == "Transfer" and not uses_ccbc_transfer:
        validation_error = (
            "Transfer cases must use the supported CCBC transfer dataset."
        )
    elif (
        comparison_catalog_year is not None
        and comparison_catalog_year == catalog_year
    ):
        validation_error = (
            "The comparison catalog year must be different from the primary "
            "catalog year."
        )
    elif not ground_truth_explanation.strip():
        validation_error = "Ground-truth explanation is required."
    elif not source_title.strip():
        validation_error = "An official source title is required."
    elif not source_location.strip():
        validation_error = (
            "A source location is required. Enter page(s), row(s), a section, "
            "or another precise locator."
        )

    cases = load_cases()

    if (
        not validation_error
        and case_id_exists(
            cases,
            normalized_case_id,
            exclude_case_id=editing_case_id,
        )
    ):
        validation_error = (
            f"A case with ID {normalized_case_id} already exists."
        )

    if validation_error:
        st.error(validation_error)
    else:
        ground_truth = {
            "expected_intent": expected_intent,
            "expected_status": expected_status,
            "expected_prerequisites": parse_list(
                expected_prerequisites_text
            ),
            "expected_equivalencies": parse_list(
                expected_equivalencies_text
            ),
            "satisfied_requirements": parse_list(
                satisfied_requirements_text
            ),
            "remaining_requirements": parse_list(
                remaining_requirements_text
            ),
            "missing_prerequisites": parse_list(
                missing_prerequisites_text
            ),
            "catalog_findings": parse_list(catalog_findings_text),
            "explanation": ground_truth_explanation.strip(),
        }

        new_case = {
            "case_id": normalized_case_id,
            "category": case_category,
            "program": program.strip() if program.strip() else None,
            "catalog_year": catalog_year,
            "comparison_catalog_year": comparison_catalog_year,
            "question": question.strip(),
            "student_record": {
                "completed_courses": parse_list(completed_courses_text),
                "in_progress_courses": parse_list(in_progress_courses_text),
                "transfer_institution": (
                    "CCBC" if uses_ccbc_transfer else None
                ),
                "transfer_courses": transfer_courses,
            },
            "ground_truth": ground_truth,
            "source": {
                "title": source_title.strip(),
                "location_type": source_location_type.lower(),
                "location": source_location.strip(),
                "pages": (
                    source_location.strip()
                    if source_location_type == "Pages"
                    else None
                ),
                "url": source_url.strip() if source_url.strip() else None,
            },
            "notes": notes.strip() if notes.strip() else None,
        }

        if editing_case_id:
            updated = False
            for index, existing_case in enumerate(cases):
                if existing_case.get("case_id") == editing_case_id:
                    cases[index] = new_case
                    updated = True
                    break

            if not updated:
                st.error(
                    f"Could not find {editing_case_id} to update."
                )
            else:
                save_cases(cases)
                st.session_state["flash_message"] = (
                    f"{normalized_case_id} updated successfully."
                )
                st.session_state["reset_editor"] = True
                st.rerun()
        else:
            cases.append(new_case)
            save_cases(cases)
            st.session_state["flash_message"] = (
                f"{normalized_case_id} saved successfully."
            )
            st.session_state["reset_editor"] = True
            st.rerun()


# ---------------------------------------------------------
# Existing cases
# ---------------------------------------------------------

st.divider()
st.subheader("Existing Evaluation Cases")

cases = load_cases()

if not cases:
    st.info("No evaluation cases have been created yet.")
else:
    st.write(f"**Total cases: {len(cases)}**")

    for index, case in enumerate(cases):
        case_id_value = case.get("case_id", "UNKNOWN")

        with st.expander(
            f"{case_id_value} — "
            f"{case.get('category', 'Uncategorized')}"
        ):
            info_col1, info_col2 = st.columns(2)

            with info_col1:
                st.write(
                    f"**Program:** {display_value(case.get('program'))}"
                )
                st.write(
                    "**Primary Catalog Year:** "
                    f"{display_value(case.get('catalog_year'))}"
                )
                st.write(
                    "**Comparison Catalog Year:** "
                    f"{display_value(case.get('comparison_catalog_year'))}"
                )

            with info_col2:
                student_record = case.get("student_record", {})
                ground_truth = case.get("ground_truth", {})

                st.write(
                    "**Transfer Institution:** "
                    f"{display_value(student_record.get('transfer_institution'))}"
                )
                st.write(
                    "**Expected Intent:** "
                    f"{display_value(ground_truth.get('expected_intent'))}"
                )
                st.write(
                    "**Expected Status:** "
                    f"{display_value(ground_truth.get('expected_status'))}"
                )

            st.write(
                f"**Question:** {display_value(case.get('question'))}"
            )
            st.write(
                "**Ground Truth:** "
                f"{display_value(ground_truth.get('explanation'))}"
            )

            source = case.get("source", {})
            source_location_value = (
                source.get("location")
                or source.get("pages")
            )
            source_location_type_value = source.get("location_type")
            if not source_location_type_value:
                source_location_type_value = (
                    "pages" if source.get("pages") else "location"
                )

            st.write(
                "**Source:** "
                f"{display_value(source.get('title'))} — "
                f"{source_location_type_value.title()}: "
                f"{display_value(source_location_value)}"
            )

            internal_notes = case.get("notes")
            if internal_notes:
                st.write(
                    "**Internal Notes:** "
                    f"{internal_notes}"
                )

            with st.expander("View raw JSON"):
                st.json(case)

            edit_col, delete_col = st.columns(2)

            with edit_col:
                if st.button(
                    "Edit Case",
                    key=f"edit_{index}_{case_id_value}",
                    use_container_width=True,
                ):
                    st.session_state["pending_edit_case_id"] = (
                        case_id_value
                    )
                    st.rerun()

            with delete_col:
                if st.button(
                    "Delete Case",
                    key=f"delete_{index}_{case_id_value}",
                    use_container_width=True,
                ):
                    updated_cases = [
                        existing_case
                        for existing_case in cases
                        if existing_case.get("case_id") != case_id_value
                    ]
                    save_cases(updated_cases)

                    if editing_case_id == case_id_value:
                        st.session_state["reset_editor"] = True

                    st.session_state["flash_message"] = (
                        f"{case_id_value} deleted."
                    )
                    st.rerun()
