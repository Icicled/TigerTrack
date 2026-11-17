import streamlit as st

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

st.caption(
    f"Selected model: {selected_model} | "
    "No RAG, academic rule engine, or external retrieval"
)

st.info(
    "This is the baseline version of TigerTrack. "
    "Responses are generated using only the information you provide "
    "and the selected model's pretrained knowledge."
)


# ---------------------------------------------------------
# Baseline form
# ---------------------------------------------------------

with st.form("baseline_form"):
    question = st.text_area(
        "Ask a question",
        placeholder=(
            "Example: What are the prerequisites for "
            "ITEC 315 at Towson University?"
        ),
        height=120,
    )

    student_information = st.text_area(
        "Student course information (optional)",
        placeholder=(
            "Example: Completed CIS 211, COSC 236, "
            "and MATH 263."
        ),
        height=100,
    )

    submitted = st.form_submit_button(
        "Ask TigerTrack",
        use_container_width=True,
    )


# ---------------------------------------------------------
# Response
# ---------------------------------------------------------

if submitted:
    if not question.strip():
        st.warning("Please enter a question.")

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

        except ModelUnavailableError as error:
            st.warning(str(error))

        except Exception:
            st.error(
                "An unexpected error occurred while processing "
                "the request."
            )
            raise
