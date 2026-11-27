import streamlit as st

from src.app_safety import (
    MAX_INPUT_CHARS, PUBLIC_CHAT_NOTICE, BASELINE_NOTICE,
    SHORT_PRIVACY_NOTICE, SHORT_BASELINE_NOTICE,
    check_baseline_submission,
)

from src.baseline import (
    DEFAULT_MODEL_NAME,
    MODEL_OPTIONS,
    ModelUnavailableError,
    ask_baseline,
)


st.set_page_config(
    page_title="TigerTrack Baseline",
    page_icon="🐯",
    layout="centered",
)

st.title("🐯 TigerTrack")
st.subheader("Baseline System")

# ---------------------------------------------------------
# Model selector
# ---------------------------------------------------------

with st.sidebar:
    st.markdown("### Model settings")
    model_labels = list(MODEL_OPTIONS.keys())

    default_label = next(
        label
        for label, model_id in MODEL_OPTIONS.items()
        if model_id == DEFAULT_MODEL_NAME
    )

    selected_model_label = st.selectbox(
        "Baseline model",
        model_labels,
        index=model_labels.index(default_label),
        help=(
            "Choose the Gemini model used for this baseline request. "
            "For final evaluation, use one fixed model consistently."
        ),
    )

    selected_model = MODEL_OPTIONS[selected_model_label]
    st.caption(f"{selected_model} · Zero-shot · No catalog retrieval")
    with st.expander("Privacy & academic limitations", expanded=False):
        st.caption(PUBLIC_CHAT_NOTICE)
        st.caption(BASELINE_NOTICE)
        st.caption(f"Combined input limit: {MAX_INPUT_CHARS:,} characters.")


# ---------------------------------------------------------
# Baseline form
# ---------------------------------------------------------

st.caption("Zero-shot model · No catalog retrieval")
st.caption(SHORT_PRIVACY_NOTICE)

with st.form("baseline_form", clear_on_submit=True):
    question = st.text_area(
        "Ask a question",
        placeholder=(
            "Example: What are the prerequisites for "
            "ITEC 315 at Towson University?"
        ),
        height=120,
        max_chars=MAX_INPUT_CHARS,
    )

    student_information = st.text_area(
        "Student course information (optional)",
        placeholder=(
            "Example: Completed CIS 211, COSC 236, "
            "and MATH 263."
        ),
        height=100,
        max_chars=MAX_INPUT_CHARS,
        help=f"Both fields combined: {MAX_INPUT_CHARS:,} characters maximum.",
    )

    submitted = st.form_submit_button(
        "Ask TigerTrack",
        width='stretch',
    )


# ---------------------------------------------------------
# Response
# ---------------------------------------------------------

if submitted:
    decision = check_baseline_submission(question, student_information)
    if not decision.allowed:
        st.warning(decision.message)

    else:
        try:
            with st.spinner(
                f"Generating response with {selected_model_label}..."
            ):
                response = ask_baseline(
                    question=question.strip(),
                    student_information=(
                        student_information.strip()
                        if student_information.strip()
                        else None
                    ),
                    model_name=selected_model,
                )

            st.markdown("### Response")
            st.caption(
                f"Model used: `{selected_model}` "
                f"({selected_model_label})"
            )
            st.write(response)
            st.caption(SHORT_BASELINE_NOTICE)

        except ModelUnavailableError:
            st.warning("The selected model is unavailable. Please try again later.")

        except Exception:
            st.error(
                "An unexpected error occurred while processing "
                "the request."
            )
