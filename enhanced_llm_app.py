fromfrom __future__ import annotations

import streamlit as st

from src.enhanced_llm import (
    ask_fully_enhanced,
    get_evidence,
)
from src.request_parser import DEFAULT_PARSER_MODEL
from src.response_generator import DEFAULT_RESPONSE_MODEL


st.set_page_config(
    page_title="TigerTrack Fully Enhanced",
    page_icon="🐯",
    layout="wide",
)


# ---------------------------------------------------------
# Session state
# ---------------------------------------------------------

if "messages" not in st.session_state:
    st.session_state.messages = []

if "show_debug" not in st.session_state:
    st.session_state.show_debug = False


# ---------------------------------------------------------
# Sidebar
# ---------------------------------------------------------

with st.sidebar:
    st.title("🐯 TigerTrack")
    st.caption("Fully Enhanced System")

    st.markdown("### System status")
    st.success("Structured request parser")
    st.success("Python orchestrator")
    st.success("Transfer equivalency service")
    st.success("Grounded Gemini response generator")
    st.warning("Catalog RAG — not connected")
    st.warning("Prerequisite service — not connected")
    st.warning("Degree-status engine — not connected")
    st.warning("Policy service — not connected")

    st.divider()

    st.markdown("### Models")
    st.caption("Parser")
    st.code(DEFAULT_PARSER_MODEL, language=None)

    st.caption("Final response")
    st.code(DEFAULT_RESPONSE_MODEL, language=None)

    st.session_state.show_debug = st.toggle(
        "Show request details",
        value=st.session_state.show_debug,
        help=(
            "Show the structured request, grounded result, parser metadata, "
            "and final-response metadata."
        ),
    )

    if st.button("Clear conversation", width='stretch'):
        st.session_state.messages = []
        st.rerun()


# ---------------------------------------------------------
# Header
# ---------------------------------------------------------

st.title("🐯 TigerTrack")
st.subheader("Fully Enhanced Academic Assistant")

st.caption(
    "Gemini semantic parsing → deterministic academic tools → "
    "grounded Gemini response generation"
)

st.info(
    "TigerTrack provides academic information and requirement checks. "
    "It is not an academic advisor and does not make personalized "
    "schedule, drop/withdraw, professor, or major-selection decisions."
)


# ---------------------------------------------------------
# Rendering helpers
# ---------------------------------------------------------

def render_status(result: dict) -> None:
    status = result.get("status")

    if not status:
        return

    if status in {"EQUIVALENT_FOUND", "SATISFIED"}:
        st.success(status.replace("_", " ").title())
    elif status in {
        "REQUIRES_OFFICIAL_REVIEW",
        "INSUFFICIENT_INFORMATION",
        "NOT_IMPLEMENTED",
    }:
        st.warning(status.replace("_", " ").title())
    elif status in {"OUT_OF_SCOPE", "ADVISOR_REQUIRED", "NOT_SATISFIED"}:
        st.info(status.replace("_", " ").title())
    else:
        st.caption(f"Status: `{status}`")


def render_assistant_payload(payload: dict) -> None:
    final_answer = payload.get(
        "final_answer",
        "TigerTrack could not generate a response.",
    )
    result = payload.get("result", {})

    st.markdown(final_answer)
    render_status(result)

    evidence = get_evidence(payload)

    if evidence:
        with st.expander("Source evidence", expanded=False):
            st.caption(
                "Grounding evidence from the CCBC transfer-equivalency workbook."
            )
            st.dataframe(
                evidence,
                width='stretch',
                hide_index=True,
            )

    parser_info = payload.get("parser", {})
    response_info = payload.get("response_generator", {})

    parser_mode = parser_info.get("mode")
    parser_model = parser_info.get("model")
    response_mode = response_info.get("mode")
    response_model = response_info.get("model")

    if parser_mode == "gemini_structured":
        if response_mode == "gemini_grounded_response":
            st.caption(
                f"Parsed with `{parser_model}` • "
                f"Grounded response generated with `{response_model}`"
            )
        elif response_info.get("fallback_used"):
            st.caption(
                f"Parsed with `{parser_model}` • "
                "Final-response model unavailable; deterministic formatter used."
            )

    if parser_mode == "deterministic_fallback":
        st.warning(
            "The structured parser was unavailable. "
            "TigerTrack used its deterministic fallback router."
        )

    if st.session_state.show_debug:
        with st.expander("Request details", expanded=False):
            st.markdown("**Structured request / route**")
            st.json(payload.get("route", {}))

            st.markdown("**Grounded academic result**")
            st.json(result)

            st.markdown("**Parser metadata**")
            st.json(parser_info)

            st.markdown("**Final-response metadata**")
            st.json(response_info)


# ---------------------------------------------------------
# Empty-state examples
# ---------------------------------------------------------

if not st.session_state.messages:
    st.markdown("### Try a question")

    cols = st.columns(3)

    examples = [
        (
            "Transfer requirement",
            "yo i took csit211 at ccbc already does that count as cis211 "
            "when i get to towson",
        ),
        (
            "Reverse transfer lookup",
            "What classes at CCBC fulfill Towson's COSC 175 requirement?",
        ),
        (
            "Future degree-status route",
            "I'm on the 2022-2023 Systems track. What requirements do I "
            "still need after my completed courses?",
        ),
    ]

    for col, (label, example) in zip(cols, examples):
        with col:
            st.markdown(f"**{label}**")
            st.caption(example)


# ---------------------------------------------------------
# Conversation history
# ---------------------------------------------------------

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        if message["role"] == "user":
            st.markdown(message["content"])
        else:
            render_assistant_payload(message["payload"])


# ---------------------------------------------------------
# Chat input
# ---------------------------------------------------------

question = st.chat_input(
    "Ask about Towson Information Systems requirements, prerequisites, "
    "or CCBC transfer equivalencies..."
)

if question:
    st.session_state.messages.append(
        {
            "role": "user",
            "content": question,
        }
    )

    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        with st.spinner("TigerTrack is checking grounded academic data..."):
            try:
                payload = ask_fully_enhanced(question)
            except Exception as error:
                st.error("TigerTrack could not process this request.")

                if st.session_state.show_debug:
                    st.exception(error)

                payload = {
                    "result": {
                        "status": "ERROR",
                    },
                    "final_answer": (
                        "TigerTrack encountered an unexpected error."
                    ),
                    "response_generator": {
                        "mode": "error",
                    },
                }

        render_assistant_payload(payload)

    st.session_state.messages.append(
        {
            "role": "assistant",
            "payload": payload,
        }
    )
