import time
from google.genai import errors
from config.gemini_config import GEMINI_MODEL, get_gemini_client


def generate_text(
    prompt: str,
    system_instruction: str = "",
    model: str | None = None,
    max_retries: int = 3,
) -> str:
    """Send a text prompt to Gemini and return the reply safely."""
    clean_prompt = prompt.strip()
    if not clean_prompt:
        raise ValueError("Prompt cannot be empty.")

    chosen_model = (model or GEMINI_MODEL).strip()
    if not chosen_model:
        raise ValueError("GEMINI_MODEL is empty in ~/QUANTIX-AI-NEW/.env")

    if system_instruction.strip():
        full_prompt = (
            f"Instructions:\n{system_instruction.strip()}\n\n"
            f"Request:\n{clean_prompt}"
        )
    else:
        full_prompt = clean_prompt

    client = get_gemini_client()
    wait_seconds = 2

    for attempt in range(1, max_retries + 1):
        try:
            response = client.models.generate_content(
                model=chosen_model,
                contents=full_prompt,
            )
            text = (response.text or "").strip()
            if not text:
                raise RuntimeError("Gemini returned an empty response.")
            return text
        except errors.ServerError:
            if attempt == max_retries:
                raise
            print(
                f"Gemini server is busy (attempt {attempt}/{max_retries}). "
                f"Waiting {wait_seconds} seconds..."
            )
            time.sleep(wait_seconds)
            wait_seconds *= 2

    raise RuntimeError("Could not get a response from Gemini.")
