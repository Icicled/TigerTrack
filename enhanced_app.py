from __future__ import annotations

import streamlit as st

from src.enhanced import (
    ask_enhanced,
    build_user_summary,
    collect_transfer_evidence,
)
from src.request_parser import DEFAULT_PARSER_MODEL


st.set_page_config(
    page_title="TigerTrack Enhanced",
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
    st.caption("Enhanced System")

    st.markdown("### System status")

    st.success("Structured request parser")
    st.success("Transfer equivalency service")
    st.warning("Catalog RAG — not connected")
    st.warning("Prerequisite service — not connected")
    st.warning("Degree-status engine — not connected")
    st.warning("Policy service — not connected")

    st.divider()

    st.markdown("### Parser")
    st.code(DEFAULT_PARSER_MODEL, language=None)

    st.session_state.show_debug = st.toggle(
        "Show request details",
        value=st.session_state.show_debug,
        help=(
            "Show the structured request produced by the semantic parser "
            "and the raw orchestrator result."
        ),
    )

    if st.button("Clear conversation", width='stretch'):
        st.session_state.messages = []
        st.rerun()


# ---------------------------------------------------------
# Header
# ---------------------------------------------------------

st.title("🐯 TigerTrack")
st.subheader("Enhanced Academic Assistant")

st.caption(
    "Structured Gemini parsing + deterministic academic tools. "
    "Only connected services are allowed to produce grounded results."
)

st.info(
    "TigerTrack provides academic information and requirement checks. "
    "It is not an academic advisor and does not make personalized "
    "schedule, drop/withdraw, professor, or major-selection decisions."
)


# ---------------------------------------------------------
# Helpers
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
    result = payload.get("result", {})

    st.markdown(build_user_summary(payload))
    render_status(result)

    evidence = collect_transfer_evidence(payload)

    if evidence:
        with st.expander("Source evidence", expanded=False):
            st.caption(
                "Evidence from the CCBC transfer-equivalency workbook."
            )
            st.dataframe(
                evidence,
                width='stretch',
                hide_index=True,
            )

    parser_info = payload.get("parser", {})
    route = payload.get("route", {})

    if parser_info:
        mode = parser_info.get("mode")
        model = parser_info.get("model")

        if mode == "gemini_structured":
            st.caption(
                f"Parsed with `{model}` using the TigerTrackRequest schema."
            )
        elif mode == "deterministic_fallback":
            st.warning(
                "The structured parser was unavailable. "
                "TigerTrack used the deterministic fallback router."
            )

    if st.session_state.show_debug:
        with st.expander("Request details", expanded=False):
            st.markdown("**Structured request / route**")
            st.json(route)

            st.markdown("**Raw orchestrator result**")
            st.json(result)

            if parser_info:
                st.markdown("**Parser metadata**")
                st.json(parser_info)


# ---------------------------------------------------------
# Conversation history
# ---------------------------------------------------------

if not st.session_state.messages:
    st.markdown("### Try a question")

    cols = st.columns(3)

    examples = [
        (
            "Transfer lookup",
            "What classes at CCBC fulfill Towson's COSC 175 requirement?",
        ),
        (
            "Messy transfer question",
            "yo i took csit211 at ccbc already does that count as cis211 "
            "when i get to towson",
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
        with st.spinner("TigerTrack is checking your request..."):
            try:
                payload = ask_enhanced(question)
            except Exception as error:
                st.error(
                    "TigerTrack could not process this request."
                )

                if st.session_state.show_debug:
                    st.exception(error)

                payload = {
                    "result": {
                        "status": "ERROR",
                        "message": (
                            "TigerTrack encountered an unexpected error."
                        ),
                    }
                }

        render_assistant_payload(payload)

    st.session_state.messages.append(
        {
            "role": "assistant",
            "payload": payload,
        }
    )
