import streamlit as st

from src.baseline import (
    MODEL_NAME,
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

st.caption(
    f"Model: {MODEL_NAME} | "
    "No RAG, academic rule engine, or external retrieval"
)

st.info(
    "This is the baseline version of TigerTrack. "
    "Responses are generated using only the information you provide "
    "and the model's pretrained knowledge."
)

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

if submitted:
    if not question.strip():
        st.warning("Please enter a question.")

    else:
        try:
            with st.spinner("Generating response..."):
                response = ask_baseline(
                    question=question.strip(),
                    student_information=(
                        student_information.strip()
                        if student_information.strip()
                        else None
                    ),
                )

            st.markdown("### Response")
            st.write(response)

        except ModelUnavailableError as error:
            st.warning(str(error))

        except Exception:
            st.error(
                "An unexpected error occurred while processing "
                "the request."
            )
            raise