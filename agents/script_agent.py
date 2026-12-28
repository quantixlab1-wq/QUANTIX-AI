from datetime import datetime
from pathlib import Path
import re

from core.gemini_service import generate_text

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONTENT_DIR = PROJECT_ROOT / "content"


def make_safe_filename(topic: str) -> str:
    """Turn a topic into a clean filename without special characters."""
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", topic.lower()).strip("_")
    slug = slug[:40] or "script"
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{timestamp}_{slug}.txt"


def create_short_script(
    topic: str,
    language: str = "Simple English",
    seconds: int = 30,
) -> tuple[str, Path]:
    """Generate a YouTube Shorts script with Gemini and save it in content/."""
    clean_topic = topic.strip()
    if not clean_topic:
        raise ValueError("Topic cannot be empty.")

    system_instruction = (
        "You are a YouTube Shorts script writer. "
        "Write clear, engaging, easy-to-speak scripts with no complicated words. "
        "Include these sections: TITLE, HOOK (first 3 seconds), VOICEOVER, "
        "VISUAL SCENES, and CAPTION + HASHTAGS."
    )

    prompt = (
        f"Write a {seconds}-second YouTube Shorts script.\n"
        f"Topic: {clean_topic}\n"
        f"Language: {language}\n"
        "Format: 9:16 vertical video."
    )

    script_text = generate_text(
        prompt=prompt,
        system_instruction=system_instruction,
    )

    CONTENT_DIR.mkdir(parents=True, exist_ok=True)
    output_path = CONTENT_DIR / make_safe_filename(clean_topic)
    output_path.write_text(script_text, encoding="utf-8")
    return script_text, output_path


def main() -> None:
    print("=== QUANTIX AI: Shorts Script Agent ===")
    topic = input("Enter video topic: ").strip()
    if not topic:
        print("No topic entered. Please try again.")
        return

    language = input("Language (press Enter for Simple English): ").strip()
    if not language:
        language = "Simple English"

    print("\nGenerating script with Gemini...")
    script_text, output_path = create_short_script(topic=topic, language=language)

    print("\n--- GENERATED SCRIPT ---")
    print(script_text)
    print("\n------------------------")
    print(f"Saved safely to: {output_path}")


if __name__ == "__main__":
    main()
