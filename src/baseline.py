import os
from pathlib import Path

from dotenv import load_dotenv
from google import genai


# ---------------------------------------------------------
# Model configuration
# ---------------------------------------------------------

MODEL_OPTIONS = {
    "Gemini 3.8 Flash": "gemini-3.8-flash",
    "Gemini 3.5 Flash-Lite": "gemini-3.5-flash-lite",
    "Gemini 3.6 Flash": "gemini-3.6-flash",
}

DEFAULT_MODEL_NAME = "gemini-3.8-flash"

# Backward-compatible name used by the evaluation runner.
MODEL_NAME = DEFAULT_MODEL_NAME


# ---------------------------------------------------------
# Paths and Gemini client
# ---------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent
PROMPT_PATH = BASE_DIR / "prompts" / "baseline_system.txt"

load_dotenv(BASE_DIR / ".env")

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    raise ValueError(
        "GEMINI_API_KEY was not found. "
        "Make sure it exists in your .env file."
    )

client = genai.Client(api_key=api_key)


# ---------------------------------------------------------
# Exceptions
# ---------------------------------------------------------

class ModelUnavailableError(Exception):
    """Raised when the selected Gemini model is temporarily unavailable."""
    pass


# ---------------------------------------------------------
# Helpers
# ---------------------------------------------------------

def load_system_prompt() -> str:
    """Load the baseline system instruction."""
    return PROMPT_PATH.read_text(encoding="utf-8").strip()


def get_model_label(model_name: str) -> str:
    """Return the friendly display name for a Gemini model ID."""
    for label, model_id in MODEL_OPTIONS.items():
        if model_id == model_name:
            return label
    return model_name


# ---------------------------------------------------------
# Baseline API call
# ---------------------------------------------------------

def ask_baseline(
    question: str,
    student_information: str | None = None,
    model_name: str = DEFAULT_MODEL_NAME,
) -> str:
    """
    Send a question to the selected baseline Gemini model.

    The baseline receives no Towson knowledge base,
    retrieval tools, structured academic rules,
    or deterministic rule engine.
    """

    if model_name not in MODEL_OPTIONS.values():
        raise ValueError(
            f"Unsupported baseline model: {model_name}"
        )

    user_input = f"Question:\n{question}"

    if student_information:
        user_input += (
            "\n\nStudent-provided information:\n"
            f"{student_information}"
        )

    try:
        interaction = client.interactions.create(
            model=model_name,
            system_instruction=load_system_prompt(),
            input=user_input,
            store=False,
        )

        return interaction.output_text

    except Exception as error:
        error_message = str(error).lower()

        if (
            "503" in error_message
            or "service_unavailable" in error_message
            or "high demand" in error_message
        ):
            raise ModelUnavailableError(
                f"{get_model_label(model_name)} is currently experiencing "
                "high demand. Try another model or try this request again "
                "shortly."
            ) from error

        raise


# ---------------------------------------------------------
# Command-line fallback
# ---------------------------------------------------------

def main():
    print("=" * 60)
    print("TigerTrack Baseline")
    print(f"Default model: {get_model_label(DEFAULT_MODEL_NAME)}")
    print("No RAG, academic rules, or external retrieval")
    print("=" * 60)

    question = input("\nEnter a question: ").strip()

    if not question:
        print("No question entered.")
        return

    print(
        "\nOptional: Enter student course information."
        "\nPress Enter to skip."
    )
    student_information = input("> ").strip()

    if not student_information:
        student_information = None

    try:
        response = ask_baseline(
            question=question,
            student_information=student_information,
            model_name=DEFAULT_MODEL_NAME,
        )

        print(
            f"\n--- Baseline Response "
            f"({get_model_label(DEFAULT_MODEL_NAME)}) ---\n"
        )
        print(response)

    except ModelUnavailableError as error:
        print(f"\n{error}")


if __name__ == "__main__":
    main()
