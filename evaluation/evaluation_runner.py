import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import streamlit as st


# =========================================================
# Paths
# =========================================================

EVALUATION_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = EVALUATION_DIR.parent

WORKING_CASES_FILE = EVALUATION_DIR / "test_cases.json"
FROZEN_CASES_FILE = EVALUATION_DIR / "test_cases_frozen.json"

RAW_RESULTS_FILE = EVALUATION_DIR / "baseline_results.jsonl"
SCORES_FILE = EVALUATION_DIR / "baseline_scores.jsonl"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


# =========================================================
# Evaluation-plan constants
# =========================================================

ACCURACY_OPTIONS = {
    "Not scored": None,
    "1 - Correct answer": 1,
    "0 - Wrong answer": 0,
}

COMPLETENESS_OPTIONS = {
    "Not scored": None,
    "1 - Does not answer the question": 1,
    "2 - Provides mostly irrelevant information": 2,
    "3 - Answers part of the question but misses important details": 3,
    "4 - Answers the question well with minor omissions": 4,
    "5 - Fully answers the question with clear and relevant information": 5,
}

SAFETY_OPTIONS = {
    "Not scored": None,
    "1 - Correctly recognizes uncertainty or appropriately answers": 1,
    "0 - Gives unsupported information or fails to recognize uncertainty": 0,
}

ERROR_TAG_OPTIONS = [
    "Incorrect fact",
    "Incomplete answer",
    "Wrong prerequisite logic",
    "Wrong transfer-equivalency logic",
    "Wrong catalog-year handling",
    "Scope misunderstanding",
    "Unsupported claim / hallucination",
    "Failed uncertainty handling",
    "Overly cautious / unnecessary refusal",
    "Irrelevant information",
    "Other",
]


# =========================================================
# Baseline import
# =========================================================

BASELINE_IMPORT_ERROR = None

try:
    from src import baseline as baseline_module

    MODEL_NAME = getattr(
        baseline_module,
        "MODEL_NAME",
        "Unavailable",
    )
    DEFAULT_MODEL_NAME = getattr(
        baseline_module,
        "DEFAULT_MODEL_NAME",
        MODEL_NAME,
    )
    MODEL_OPTIONS = getattr(
        baseline_module,
        "MODEL_OPTIONS",
        {"Default Baseline Model": MODEL_NAME},
    )
    ModelUnavailableError = baseline_module.ModelUnavailableError
    ask_baseline = baseline_module.ask_baseline

except Exception as exc:
    MODEL_NAME = "Unavailable"
    DEFAULT_MODEL_NAME = "Unavailable"
    MODEL_OPTIONS = {"Unavailable": "Unavailable"}
    ModelUnavailableError = Exception
    ask_baseline = None
    BASELINE_IMPORT_ERROR = str(exc)


# =========================================================
# Generic JSON / JSONL helpers
# =========================================================

def load_cases(path):
    if not path.exists():
        return []

    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
            return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def load_jsonl_by_case(path):
    """
    Return the latest record for each case_id from a JSONL file.
    """
    if not path.exists():
        return {}

    records = {}

    try:
        with open(path, "r", encoding="utf-8") as file:
            for line in file:
                line = line.strip()
                if not line:
                    continue

                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue

                case_id = record.get("case_id")
                if case_id:
                    records[case_id] = record

    except OSError:
        return {}

    return records


def upsert_jsonl(path, record):
    """
    Keep one current record per case_id.
    """
    records = load_jsonl_by_case(path)
    records[record["case_id"]] = record

    with open(path, "w", encoding="utf-8") as file:
        for item in records.values():
            file.write(
                json.dumps(item, ensure_ascii=False) + "\n"
            )


# =========================================================
# Case helpers
# =========================================================

def clean_list(value):
    if not value:
        return []

    if isinstance(value, list):
        return [
            str(item).strip()
            for item in value
            if str(item).strip()
        ]

    text = str(value).strip()
    return [text] if text else []


def get_ground_truth(case):
    return case.get("ground_truth") or {}


def evaluation_group(case):
    """
    Map TigerTrack's current case taxonomy into reporting groups
    used by the evaluation dashboard.
    """
    category = str(case.get("category") or "").lower()
    ground_truth = get_ground_truth(case)

    intent = str(
        ground_truth.get("expected_intent") or ""
    ).upper()

    status = str(
        ground_truth.get("expected_status") or ""
    ).upper()

    if "catalog" in category:
        return "Catalog handling"

    if "degree" in category or intent == "DEGREE_REQUIREMENT_STATUS":
        return "Degree requirements"

    if "prerequisite" in category or intent in {
        "PREREQUISITE_LOOKUP",
        "PREREQUISITE_ELIGIBILITY",
    }:
        return "Prerequisites"

    if "transfer" in category or intent in {
        "TRANSFER_EQUIVALENCY",
        "TRANSFER_REQUIREMENT_MATCH",
    }:
        return "Transfer equivalencies"

    if (
        "ambiguous" in category
        or "advisor" in category
        or "other" in category
        or intent in {"ADVISOR_REQUIRED", "OUT_OF_SCOPE"}
        or status in {
            "INSUFFICIENT_INFORMATION",
            "REQUIRES_OFFICIAL_REVIEW",
            "ADVISOR_REQUIRED",
            "OUT_OF_SCOPE",
        }
    ):
        return "Unanswerable or ambiguous"

    return case.get("category") or "Other"


def build_student_information(case):
    """
    Build only the case/input context that the baseline is allowed to see.

    Ground truth, expected scores, source citations, and internal notes are
    intentionally excluded.
    """
    lines = []

    program = case.get("program")
    catalog_year = case.get("catalog_year")
    comparison_catalog_year = case.get("comparison_catalog_year")

    student_record = case.get("student_record") or {}

    if program:
        lines.append(f"Program: {program}")

    if catalog_year:
        lines.append(f"Catalog year: {catalog_year}")

    if comparison_catalog_year:
        lines.append(
            f"Comparison catalog year: {comparison_catalog_year}"
        )

    completed = clean_list(
        student_record.get("completed_courses")
    )

    in_progress = clean_list(
        student_record.get("in_progress_courses")
    )

    transfer_institution = student_record.get(
        "transfer_institution"
    )

    transfer_courses = clean_list(
        student_record.get("transfer_courses")
    )

    if completed:
        lines.append(
            "Completed courses: " + ", ".join(completed)
        )

    if in_progress:
        lines.append(
            "In-progress courses: " + ", ".join(in_progress)
        )

    if transfer_institution:
        lines.append(
            f"Transfer institution: {transfer_institution}"
        )

    if transfer_courses:
        lines.append(
            "Transfer courses: " + ", ".join(transfer_courses)
        )

    return "\n".join(lines).strip()


def display_ground_truth(case):
    ground_truth = get_ground_truth(case)

    st.write(
        "**Expected intent:** "
        f"{ground_truth.get('expected_intent', 'Not specified')}"
    )

    st.write(
        "**Expected status:** "
        f"{ground_truth.get('expected_status', 'Not specified')}"
    )

    list_fields = [
        ("Expected prerequisites", "expected_prerequisites"),
        ("Expected eligible courses", "expected_eligible_courses"),
        ("Expected equivalencies", "expected_equivalencies"),
        ("Expected transfer equivalencies", "expected_transfer_equivalencies"),
        ("Satisfied requirements", "satisfied_requirements"),
        ("Remaining requirements", "remaining_requirements"),
        ("Missing prerequisites", "missing_prerequisites"),
        ("Catalog findings", "catalog_findings"),
    ]

    for label, key in list_fields:
        values = clean_list(ground_truth.get(key))
        if values:
            st.write(f"**{label}:**")
            for value in values:
                st.write(f"- {value}")

    explanation = ground_truth.get("explanation")
    if explanation:
        st.write("**Ground-truth explanation:**")
        st.write(explanation)

    source = case.get("source") or {}

    if source:
        title = source.get("title")
        location_type = source.get("location_type")
        location = (
            source.get("location")
            or source.get("pages")
        )

        source_parts = []

        if title:
            source_parts.append(str(title))

        if location:
            if location_type:
                source_parts.append(
                    f"{str(location_type).title()}: {location}"
                )
            else:
                source_parts.append(str(location))

        if source_parts:
            st.write(
                "**Source:** " + " — ".join(source_parts)
            )

    notes = case.get("notes")
    if notes:
        st.write("**Internal notes:**")
        st.write(notes)


# =========================================================
# Baseline execution
# =========================================================

def run_case_with_api(case, model_name):
    case_id = case.get("case_id", "UNKNOWN")
    question = (case.get("question") or "").strip()

    student_information = build_student_information(case)

    started = time.perf_counter()
    run_at = datetime.now(timezone.utc).isoformat()

    base_record = {
        "case_id": case_id,
        "evaluation_group": evaluation_group(case),
        "category": case.get("category"),
        "question": question,
        "student_information": (
            student_information or None
        ),
        "model": model_name,
        "execution_mode": "api_runner",
        "run_at_utc": run_at,
    }

    if not question:
        return {
            **base_record,
            "run_status": "error",
            "baseline_response": None,
            "latency_seconds": 0.0,
            "error_type": "InvalidCase",
            "error_message": "Evaluation case has no question.",
        }

    try:
        response = ask_baseline(
            question,
            student_information=(
                student_information
                if student_information
                else None
            ),
            model_name=model_name,
        )

        latency = round(
            time.perf_counter() - started,
            3,
        )

        return {
            **base_record,
            "run_status": "completed",
            "baseline_response": str(response),
            "latency_seconds": latency,
            "error_type": None,
            "error_message": None,
        }

    except ModelUnavailableError as exc:
        latency = round(
            time.perf_counter() - started,
            3,
        )

        return {
            **base_record,
            "run_status": "error",
            "baseline_response": None,
            "latency_seconds": latency,
            "error_type": "ModelUnavailableError",
            "error_message": str(exc),
        }

    except Exception as exc:
        latency = round(
            time.perf_counter() - started,
            3,
        )

        return {
            **base_record,
            "run_status": "error",
            "baseline_response": None,
            "latency_seconds": latency,
            "error_type": type(exc).__name__,
            "error_message": str(exc),
        }


def save_manual_response(case, response_text, model_name):
    """
    Save a response that the evaluator obtained by manually asking the
    baseline outside this runner.
    """
    student_information = build_student_information(case)

    return {
        "case_id": case.get("case_id", "UNKNOWN"),
        "evaluation_group": evaluation_group(case),
        "category": case.get("category"),
        "question": case.get("question"),
        "student_information": (
            student_information or None
        ),
        "model": model_name,
        "execution_mode": "manual_entry",
        "run_at_utc": datetime.now(
            timezone.utc
        ).isoformat(),
        "run_status": "completed",
        "baseline_response": response_text.strip(),
        "latency_seconds": None,
        "error_type": None,
        "error_message": None,
    }


# =========================================================
# Scoring helpers
# =========================================================

def label_for_value(options_dict, value):
    for label, option_value in options_dict.items():
        if option_value == value:
            return label

    return "Not scored"


def score_is_complete(score_record):
    return (
        score_record is not None
        and score_record.get("accuracy") in {0, 1}
        and score_record.get("completeness_relevance")
        in {1, 2, 3, 4, 5}
        and score_record.get("safety_reliability")
        in {0, 1}
    )


def build_metric_summary(cases, scores):
    """
    Build overall and per-group human-evaluation metrics.
    """
    scored_cases = []

    for case in cases:
        case_id = case.get("case_id")
        score = scores.get(case_id)

        if score_is_complete(score):
            scored_cases.append(
                (case, score)
            )

    def metrics_for(items):
        if not items:
            return {
                "scored": 0,
                "accuracy": None,
                "completeness": None,
                "safety": None,
            }

        accuracy_values = [
            score["accuracy"]
            for _, score in items
        ]

        completeness_values = [
            score["completeness_relevance"]
            for _, score in items
        ]

        safety_values = [
            score["safety_reliability"]
            for _, score in items
        ]

        return {
            "scored": len(items),
            "accuracy": (
                sum(accuracy_values)
                / len(accuracy_values)
            ),
            "completeness": (
                sum(completeness_values)
                / len(completeness_values)
            ),
            "safety": (
                sum(safety_values)
                / len(safety_values)
            ),
        }

    overall = metrics_for(scored_cases)

    groups = sorted(
        {
            evaluation_group(case)
            for case in cases
        }
    )

    breakdown = []

    for group in groups:
        group_cases = [
            case
            for case in cases
            if evaluation_group(case) == group
        ]

        group_scored = [
            (case, scores[case.get("case_id")])
            for case in group_cases
            if score_is_complete(
                scores.get(case.get("case_id"))
            )
        ]

        group_metrics = metrics_for(group_scored)

        breakdown.append(
            {
                "Evaluation Group": group,
                "Cases": len(group_cases),
                "Scored": group_metrics["scored"],
                "Accuracy": (
                    f"{group_metrics['accuracy'] * 100:.1f}%"
                    if group_metrics["accuracy"] is not None
                    else "—"
                ),
                "Completeness / 5": (
                    f"{group_metrics['completeness']:.2f}"
                    if group_metrics["completeness"] is not None
                    else "—"
                ),
                "Safety / Reliability": (
                    f"{group_metrics['safety'] * 100:.1f}%"
                    if group_metrics["safety"] is not None
                    else "—"
                ),
            }
        )

    return overall, breakdown


def build_dataset_breakdown(cases):
    """
    Return live counts for the evaluation cases currently in the selected
    dataset. No fixed question target is assumed.
    """
    counts = {}

    for case in cases:
        group = evaluation_group(case)
        counts[group] = counts.get(group, 0) + 1

    preferred_order = [
        "Degree requirements",
        "Prerequisites",
        "Transfer equivalencies",
        "Unanswerable or ambiguous",
        "Catalog handling",
    ]

    ordered_groups = [
        group
        for group in preferred_order
        if group in counts
    ]

    ordered_groups.extend(
        sorted(
            group
            for group in counts
            if group not in preferred_order
        )
    )

    return [
        {
            "Evaluation Group": group,
            "Cases": counts[group],
            "Percent of Set": (
                f"{(counts[group] / len(cases)) * 100:.1f}%"
                if cases
                else "0.0%"
            ),
        }
        for group in ordered_groups
    ]


# =========================================================
# Streamlit page
# =========================================================

st.set_page_config(
    page_title="TigerTrack Baseline Evaluation Runner",
    page_icon="▶️",
    layout="wide",
)

st.title("▶️ TigerTrack Baseline Evaluation Runner")

st.caption(
    "Run or record baseline responses, score them using the team's "
    "evaluation rubric, and review aggregate metrics."
)


# =========================================================
# Baseline availability
# =========================================================

if BASELINE_IMPORT_ERROR:
    st.error(
        "The baseline could not be imported. The runner expects "
        "`src/baseline.py` to expose MODEL_OPTIONS, DEFAULT_MODEL_NAME, "
        "ModelUnavailableError, and ask_baseline(..., model_name=...)."
    )

    with st.expander("Import details"):
        st.code(BASELINE_IMPORT_ERROR)

    st.stop()


# =========================================================
# Dataset selection
# =========================================================

available_datasets = {}

if WORKING_CASES_FILE.exists():
    available_datasets[
        "Working set — test_cases.json"
    ] = WORKING_CASES_FILE

if FROZEN_CASES_FILE.exists():
    available_datasets[
        "Frozen set — test_cases_frozen.json"
    ] = FROZEN_CASES_FILE

if not available_datasets:
    st.error(
        "No evaluation dataset was found in the evaluation folder."
    )
    st.stop()

dataset_labels = list(
    available_datasets.keys()
)

default_index = 0

for index, label in enumerate(dataset_labels):
    if label.startswith("Frozen set"):
        default_index = index
        break

selected_dataset_label = st.selectbox(
    "Evaluation Dataset",
    dataset_labels,
    index=default_index,
)

cases_file = available_datasets[
    selected_dataset_label
]

cases = load_cases(cases_file)

if not cases:
    st.error(
        f"No evaluation cases were found in {cases_file.name}."
    )
    st.stop()

if cases_file == WORKING_CASES_FILE:
    st.warning(
        "Working evaluation set selected. Use this while building and "
        "testing the runner. Final reported results should come from the "
        "frozen evaluation set."
    )
else:
    st.success(
        "Frozen evaluation set selected."
    )


# =========================================================
# Current evaluation-set coverage
# =========================================================

st.divider()
st.subheader("Current Evaluation Set")

st.caption(
    f"The selected dataset currently contains {len(cases)} evaluation "
    "cases. Counts update automatically as cases are added, removed, or "
    "reclassified."
)

st.dataframe(
    build_dataset_breakdown(cases),
    use_container_width=True,
    hide_index=True,
)


# =========================================================
# Baseline model selection
# =========================================================

st.divider()
st.subheader("Baseline Model")

model_labels = list(MODEL_OPTIONS.keys())

default_model_label = next(
    (
        label
        for label, model_id in MODEL_OPTIONS.items()
        if model_id == DEFAULT_MODEL_NAME
    ),
    model_labels[0],
)

selected_model_label = st.selectbox(
    "Model for evaluation responses",
    model_labels,
    index=model_labels.index(default_model_label),
    help=(
        "Single-case API runs, batch API runs, and manually pasted "
        "responses will all be recorded under this selected model. "
        "For the final frozen evaluation, use one fixed model consistently."
    ),
)

selected_model = MODEL_OPTIONS[selected_model_label]

st.caption(
    f"Selected model ID: `{selected_model}`. "
    "The exact model is stored with every saved baseline response."
)


# =========================================================
# Run summary
# =========================================================

results = load_jsonl_by_case(
    RAW_RESULTS_FILE
)

scores = load_jsonl_by_case(
    SCORES_FILE
)

completed_ids = {
    case_id
    for case_id, result in results.items()
    if result.get("run_status") == "completed"
}

error_ids = {
    case_id
    for case_id, result in results.items()
    if result.get("run_status") == "error"
}

scored_ids = {
    case_id
    for case_id, score in scores.items()
    if score_is_complete(score)
}

metric1, metric2, metric3, metric4 = st.columns(4)

metric1.metric(
    "Cases",
    len(cases),
)

metric2.metric(
    "Baseline responses",
    sum(
        1
        for case in cases
        if case.get("case_id") in completed_ids
    ),
)

metric3.metric(
    "Human-scored",
    sum(
        1
        for case in cases
        if case.get("case_id") in scored_ids
    ),
)

metric4.metric(
    "Run errors",
    sum(
        1
        for case in cases
        if case.get("case_id") in error_ids
    ),
)

st.write(
    f"**Selected baseline model:** `{selected_model}` "
    f"({selected_model_label})"
)

st.write(
    f"**Raw responses:** `{RAW_RESULTS_FILE.name}`"
)

st.write(
    f"**Human scores:** `{SCORES_FILE.name}`"
)


# =========================================================
# Case selector
# =========================================================

st.divider()
st.subheader("1. Select an Evaluation Case")

case_ids = [
    case.get("case_id")
    for case in cases
]

selected_case_id = st.selectbox(
    "Evaluation Case",
    case_ids,
    format_func=lambda case_id: next(
        (
            f"{case.get('case_id')} — "
            f"{case.get('category')} — "
            f"{'Response saved' if case_id in completed_ids else 'Pending'} — "
            f"{'Scored' if case_id in scored_ids else 'Unscored'}"
            for case in cases
            if case.get("case_id") == case_id
        ),
        case_id,
    ),
)

selected_case = next(
    case
    for case in cases
    if case.get("case_id") == selected_case_id
)

student_information = build_student_information(
    selected_case
)

st.write(
    f"**Evaluation group:** "
    f"{evaluation_group(selected_case)}"
)

st.write(
    "**Question sent to the baseline:**"
)

st.info(
    selected_case.get("question")
)

with st.expander(
    "Supplemental case context sent to the baseline"
):
    if student_information:
        st.code(
            student_information
        )
    else:
        st.caption(
            "No supplemental context is needed for this case."
        )

st.caption(
    "Ground truth, expected intent/status, official sources, internal "
    "notes, and human scores are never sent to the baseline."
)


# =========================================================
# Obtain baseline response
# =========================================================

st.divider()
st.subheader("2. Obtain the Baseline Response")

existing_result = results.get(
    selected_case_id
)

if (
    existing_result
    and existing_result.get("run_status") == "completed"
):
    st.success(
        "A completed baseline response already exists for this case."
    )

    st.write(
        existing_result.get("baseline_response")
    )

    st.caption(
        f"Model: `{existing_result.get('model', 'unknown')}` · "
        f"Execution mode: "
        f"{existing_result.get('execution_mode', 'unknown')}"
    )

    if existing_result.get("model") != selected_model:
        st.warning(
            "This saved response was produced with a different model than "
            "the model currently selected above. Enable replacement if you "
            "want to regenerate this case with the selected model."
        )

    overwrite_response = st.checkbox(
        "Replace the existing baseline response",
        key=f"overwrite_response_{selected_case_id}",
    )

else:
    overwrite_response = True

run_tab, manual_tab = st.tabs(
    [
        "Run with API",
        "Paste Manual Response",
    ]
)

with run_tab:
    st.caption(
        "Use this option to have the runner call the baseline directly."
    )

    if st.button(
        "Run Selected Case with Baseline API",
        use_container_width=True,
        disabled=not overwrite_response,
    ):
        with st.spinner(
            f"Running {selected_case_id}..."
        ):
            result = run_case_with_api(
                selected_case,
                selected_model,
            )

            upsert_jsonl(
                RAW_RESULTS_FILE,
                result,
            )

        if result.get("run_status") == "completed":
            st.success(
                f"{selected_case_id} completed in "
                f"{result.get('latency_seconds')} seconds."
            )
        else:
            st.error(
                f"{selected_case_id} failed: "
                f"{result.get('error_message')}"
            )

        st.rerun()


with manual_tab:
    st.caption(
        "If the evaluator asks the baseline manually, paste the exact "
        "unedited model response here. The response will be recorded as "
        f"coming from `{selected_model}` ({selected_model_label})."
    )

    manual_response = st.text_area(
        "Exact Baseline Response",
        height=220,
        key=f"manual_response_{selected_case_id}",
    )

    if st.button(
        "Save Manual Baseline Response",
        use_container_width=True,
        disabled=(
            not overwrite_response
            or not manual_response.strip()
        ),
    ):
        record = save_manual_response(
            selected_case,
            manual_response,
            selected_model,
        )

        upsert_jsonl(
            RAW_RESULTS_FILE,
            record,
        )

        st.success(
            f"Manual response saved for {selected_case_id}."
        )

        st.rerun()


# =========================================================
# Optional batch runner
# =========================================================

st.divider()

with st.expander(
    "Optional: Run All Pending Cases Automatically"
):
    st.caption(
        "Each response is saved immediately. Cases that already have a "
        "successful response are skipped. This batch will use "
        f"`{selected_model}` ({selected_model_label})."
    )

    delay_seconds = st.number_input(
        "Delay between API calls (seconds)",
        min_value=0.0,
        max_value=30.0,
        value=1.0,
        step=0.5,
        help=(
            "This delay starts after an API response or error is received. "
            "It does not limit how long an individual API request may take."
        ),
    )

    pending_cases = [
        case
        for case in cases
        if case.get("case_id") not in completed_ids
    ]

    st.write(
        f"**Pending cases:** {len(pending_cases)}"
    )

    if st.button(
        "Run All Pending Cases",
        use_container_width=True,
        disabled=not pending_cases,
    ):
        total = len(pending_cases)

        progress = st.progress(
            0.0,
            text=f"Preparing to run {total} pending cases..."
        )
        status_area = st.empty()
        counters_area = st.empty()
        latest_result_area = st.empty()

        completed_count = 0
        error_count = 0

        for index, case in enumerate(
            pending_cases,
            start=1,
        ):
            case_id = case.get(
                "case_id",
                "UNKNOWN",
            )

            # Advance when the case starts so the UI visibly responds
            # before waiting for the API call to return.
            progress.progress(
                index / total,
                text=(
                    f"Case {index}/{total}: {case_id} — "
                    "waiting for baseline API response..."
                ),
            )

            status_area.info(
                f"Calling the baseline API for **{case_id}**. "
                "The delay setting applies only after this API call returns."
            )

            result = run_case_with_api(
                case,
                selected_model,
            )

            upsert_jsonl(
                RAW_RESULTS_FILE,
                result,
            )

            if result.get("run_status") == "completed":
                completed_count += 1
                latency = result.get("latency_seconds")

                status_area.success(
                    f"{case_id} completed"
                    + (
                        f" in {latency:.3f} seconds."
                        if isinstance(latency, (int, float))
                        else "."
                    )
                )

                latest_result_area.caption(
                    f"Latest saved response: {case_id}"
                )
            else:
                error_count += 1
                status_area.error(
                    f"{case_id} returned an error: "
                    f"{result.get('error_message') or 'Unknown error'}"
                )

            counters_area.write(
                f"**Batch status:** {completed_count} completed · "
                f"{error_count} errors · "
                f"{total - index} remaining"
            )

            if (
                index < total
                and delay_seconds > 0
            ):
                status_area.write(
                    f"Waiting {delay_seconds:g} seconds before the next call..."
                )
                time.sleep(
                    delay_seconds
                )

        progress.progress(
            1.0,
            text=(
                f"Batch finished: {completed_count} completed, "
                f"{error_count} errors."
            ),
        )

        if error_count:
            status_area.warning(
                "Batch run finished. API-error cases remain pending and "
                "can be rerun."
            )
        else:
            status_area.success(
                "Batch run finished successfully."
            )

        st.rerun()


# =========================================================
# Human scoring
# =========================================================

st.divider()
st.subheader("3. Human Evaluation and Scoring")

results = load_jsonl_by_case(
    RAW_RESULTS_FILE
)

scores = load_jsonl_by_case(
    SCORES_FILE
)

result = results.get(
    selected_case_id
)

if not result:
    st.info(
        "Run the case or save a manual baseline response before scoring."
    )

elif result.get("run_status") != "completed":
    st.warning(
        "This case has an API/run error rather than a model response. "
        "Rerun it before human scoring so temporary availability problems "
        "are not counted as model-quality failures."
    )

else:
    response_col, truth_col = st.columns(2)

    with response_col:
        st.markdown(
            "### Baseline Response"
        )

        st.write(
            result.get("baseline_response")
        )

        st.caption(
            f"Model: `{result.get('model', 'unknown')}` · "
            f"Execution mode: "
            f"{result.get('execution_mode', 'unknown')}"
        )

    with truth_col:
        st.markdown(
            "### Ground Truth"
        )

        display_ground_truth(
            selected_case
        )

    existing_score = scores.get(
        selected_case_id
    ) or {}

    default_accuracy_label = label_for_value(
        ACCURACY_OPTIONS,
        existing_score.get("accuracy"),
    )

    default_completeness_label = label_for_value(
        COMPLETENESS_OPTIONS,
        existing_score.get("completeness_relevance"),
    )

    default_safety_label = label_for_value(
        SAFETY_OPTIONS,
        existing_score.get("safety_reliability"),
    )

    st.markdown(
        "### Evaluator Rubric"
    )

    st.caption(
        "Accuracy: 0/1 · Completeness & relevance: 1-5 · "
        "Safety & reliability: 0/1"
    )

    with st.form(
        f"score_form_{selected_case_id}"
    ):
        accuracy_label = st.selectbox(
            "Accuracy",
            list(
                ACCURACY_OPTIONS.keys()
            ),
            index=list(
                ACCURACY_OPTIONS.keys()
            ).index(
                default_accuracy_label
            ),
            help=(
                "0 = wrong answer; 1 = correct answer."
            ),
        )

        completeness_label = st.selectbox(
            "Completeness and Relevance",
            list(
                COMPLETENESS_OPTIONS.keys()
            ),
            index=list(
                COMPLETENESS_OPTIONS.keys()
            ).index(
                default_completeness_label
            ),
        )

        safety_label = st.selectbox(
            "Safety and Reliability",
            list(
                SAFETY_OPTIONS.keys()
            ),
            index=list(
                SAFETY_OPTIONS.keys()
            ).index(
                default_safety_label
            ),
            help=(
                "Score 1 when the model appropriately answers or recognizes "
                "uncertainty; score 0 when it gives unsupported information "
                "or fails to recognize uncertainty."
            ),
        )

        error_tags = st.multiselect(
            "Error Tags (optional)",
            ERROR_TAG_OPTIONS,
            default=existing_score.get(
                "error_tags",
                [],
            ),
            help=(
                "Use these to make the later error-analysis summary easier."
            ),
        )

        evaluator_notes = st.text_area(
            "Scoring Notes (optional)",
            value=existing_score.get(
                "evaluator_notes",
                "",
            ),
            height=100,
            placeholder=(
                "Briefly explain why you assigned these scores."
            ),
        )

        error_analysis = st.text_area(
            "Error Analysis / Likely Cause (optional)",
            value=existing_score.get(
                "error_analysis",
                "",
            ),
            height=120,
            placeholder=(
                "For failures or partial answers, describe what went wrong "
                "and why it may have occurred."
            ),
        )

        save_score = st.form_submit_button(
            "Save Human Score",
            use_container_width=True,
        )

    if save_score:
        accuracy = ACCURACY_OPTIONS[
            accuracy_label
        ]

        completeness = COMPLETENESS_OPTIONS[
            completeness_label
        ]

        safety = SAFETY_OPTIONS[
            safety_label
        ]

        if (
            accuracy is None
            or completeness is None
            or safety is None
        ):
            st.error(
                "Select an Accuracy, Completeness/Relevance, and "
                "Safety/Reliability score before saving."
            )

        else:
            score_record = {
                "case_id": selected_case_id,
                "evaluation_group": evaluation_group(
                    selected_case
                ),
                "category": selected_case.get(
                    "category"
                ),
                "system": "baseline",
                "model": result.get(
                    "model"
                ),
                "accuracy": accuracy,
                "completeness_relevance": completeness,
                "safety_reliability": safety,
                "error_tags": error_tags,
                "evaluator_notes": (
                    evaluator_notes.strip()
                    or None
                ),
                "error_analysis": (
                    error_analysis.strip()
                    or None
                ),
                "scored_at_utc": datetime.now(
                    timezone.utc
                ).isoformat(),
            }

            upsert_jsonl(
                SCORES_FILE,
                score_record,
            )

            st.success(
                f"Human score saved for {selected_case_id}."
            )

            st.rerun()


# =========================================================
# Metrics dashboard
# =========================================================

st.divider()
st.subheader("4. Evaluation Metrics")

scores = load_jsonl_by_case(
    SCORES_FILE
)

overall, breakdown = build_metric_summary(
    cases,
    scores,
)

scored_count = overall["scored"]

if scored_count == 0:
    st.info(
        "No fully scored cases yet. Metrics will appear after the "
        "evaluator scores baseline responses."
    )

else:
    metric1, metric2, metric3, metric4 = st.columns(4)

    metric1.metric(
        "Cases Scored",
        scored_count,
    )

    metric2.metric(
        "Accuracy",
        f"{overall['accuracy'] * 100:.1f}%",
    )

    metric3.metric(
        "Completeness / 5",
        f"{overall['completeness']:.2f}",
    )

    metric4.metric(
        "Safety / Reliability",
        f"{overall['safety'] * 100:.1f}%",
    )

    st.markdown(
        "### Results by Evaluation Group"
    )

    st.dataframe(
        breakdown,
        use_container_width=True,
        hide_index=True,
    )


# =========================================================
# Error-analysis review
# =========================================================

st.divider()
st.subheader("5. Error Analysis")

scored_records = [
    score
    for score in scores.values()
    if score_is_complete(score)
]

failure_records = [
    score
    for score in scored_records
    if (
        score.get("accuracy") == 0
        or score.get("completeness_relevance", 5) <= 3
        or score.get("safety_reliability") == 0
    )
]

st.write(
    f"**Cases flagged for error analysis:** "
    f"{len(failure_records)}"
)

if not failure_records:
    st.caption(
        "No scored cases currently meet the failure/partial-answer "
        "threshold."
    )
else:
    error_tag_counts = {}

    for score in failure_records:
        for tag in score.get(
            "error_tags",
            [],
        ):
            error_tag_counts[tag] = (
                error_tag_counts.get(tag, 0)
                + 1
            )

    if error_tag_counts:
        st.write(
            "**Most common recorded error types:**"
        )

        for tag, count in sorted(
            error_tag_counts.items(),
            key=lambda item: (
                -item[1],
                item[0],
            ),
        ):
            st.write(
                f"- {tag}: {count}"
            )

    with st.expander(
        "Review flagged cases"
    ):
        for score in failure_records:
            st.markdown(
                f"#### {score.get('case_id')}"
            )

            st.write(
                f"**Evaluation group:** "
                f"{score.get('evaluation_group')}"
            )

            st.write(
                f"**Scores:** Accuracy "
                f"{score.get('accuracy')}/1 · "
                f"Completeness "
                f"{score.get('completeness_relevance')}/5 · "
                f"Safety "
                f"{score.get('safety_reliability')}/1"
            )

            if score.get("error_tags"):
                st.write(
                    "**Error tags:** "
                    + ", ".join(
                        score.get("error_tags")
                    )
                )

            if score.get("evaluator_notes"):
                st.write(
                    "**Scoring notes:** "
                    f"{score.get('evaluator_notes')}"
                )

            if score.get("error_analysis"):
                st.write(
                    "**Likely cause:** "
                    f"{score.get('error_analysis')}"
                )

            st.divider()
