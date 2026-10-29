import os
from pathlib import Path

from dotenv import load_dotenv
from google import genai


MODEL_NAME = "gemini-3.6-flash"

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


class ModelUnavailableError(Exception):
    """Raised when the Gemini API is temporarily unavailable."""
    pass


def load_system_prompt() -> str:
    """Load the baseline system instruction."""
    return PROMPT_PATH.read_text(encoding="utf-8").strip()


def ask_baseline(
    question: str,
    student_information: str | None = None
) -> str:
    """
    Send a question to the baseline Gemini model.

    The baseline receives no Towson knowledge base,
    retrieval tools, structured academic rules,
    or deterministic rule engine.
    """

    user_input = f"Question:\n{question}"

    if student_information:
        user_input += (
            "\n\nStudent-provided information:\n"
            f"{student_information}"
        )

    try:
        interaction = client.interactions.create(
            model=MODEL_NAME,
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
                "Gemini is currently experiencing high demand. "
                "Please try your request again shortly."
            ) from error

        raise


def main():
    print("=" * 60)
    print("TigerTrack Baseline")
    print(f"Model: {MODEL_NAME}")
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
        )

        print("\n--- Baseline Response ---\n")
        print(response)

    except ModelUnavailableError as error:
        print(f"\n{error}")


if __name__ == "__main__":
    main()