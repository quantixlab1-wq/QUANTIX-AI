import asyncio
from datetime import datetime
from pathlib import Path
import re

import edge_tts

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONTENT_DIR = PROJECT_ROOT / "content"
VOICE_DIR = PROJECT_ROOT / "voice"

VOICES = {
    "1": ("en-IN-NeerjaExpressiveNeural", "Indian English - Female (Expressive)"),
    "2": ("en-IN-NeerjaNeural", "Indian English - Female"),
    "3": ("en-IN-PrabhatNeural", "Indian English - Male"),
    "4": ("en-US-AriaNeural", "US English - Female (Story/News)"),
    "5": ("en-US-GuyNeural", "US English - Male (Energetic)"),
    "6": ("hi-IN-SwaraNeural", "Hindi - Female"),
    "7": ("hi-IN-MadhurNeural", "Hindi - Male"),
    "8": ("mr-IN-AarohiNeural", "Marathi - Female"),
    "9": ("mr-IN-ManoharNeural", "Marathi - Male"),
}


def extract_spoken_text(script_text: str) -> str:
    """Pull only the spoken HOOK and VOICEOVER lines from a script."""
    parts: list[str] = []
    capture = False

    start_prefixes = (
        "HOOK:",
        "HOOK ",
        "HOOK(",
        "VOICEOVER:",
        "VOICEOVER ",
        "NARRATOR:",
        "NARRATOR ",
    )
    stop_prefixes = (
        "TITLE:",
        "VISUAL SCENE",
        "VISUALS:",
        "VISUAL:",
        "CAPTION",
        "HASHTAG",
    )
    skip_prefixes = (
        "SFX:",
        "SOUND:",
        "SOUND EFFECT",
        "MUSIC:",
        "CAMERA:",
    )

    for raw_line in script_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        no_md = line.replace("*", "").replace("#", "").strip()
        upper = no_md.upper()

        if upper.startswith(stop_prefixes):
            capture = False
            continue

        if upper.startswith(start_prefixes):
            capture = True
            if ":" in no_md:
                after = no_md.split(":", 1)[1].strip()
                after = re.sub(r"[\(\[].*?[\)\]]", "", after).strip()
                if after:
                    parts.append(after)
            continue

        if upper.startswith(skip_prefixes):
            continue

        if capture:
            cleaned = re.sub(r"[\(\[].*?[\)\]]", "", no_md).strip()
            cleaned = re.sub(r"\s+", " ", cleaned)
            if cleaned:
                parts.append(cleaned)

    return " ".join(parts).strip()


def get_latest_script() -> Path | None:
    """Find the newest .txt script inside content/."""
    if not CONTENT_DIR.exists():
        return None
    scripts = sorted(CONTENT_DIR.glob("*.txt"))
    return scripts[-1] if scripts else None


async def save_voiceover(
    text: str,
    output_path: Path,
    voice: str,
    rate: str = "+0%",
) -> Path:
    """Generate an MP3 file from text using edge-tts."""
    VOICE_DIR.mkdir(parents=True, exist_ok=True)
    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    await communicate.save(str(output_path))
    return output_path


def choose_voice() -> str:
    """Let the user pick one of the available neural voices."""
    print("\nChoose a voice:")
    for key, (voice_id, label) in VOICES.items():
        print(f"  {key}. {label} ({voice_id})")

    choice = input("Voice number (press Enter for 1): ").strip() or "1"
    if choice not in VOICES:
        print("Invalid choice. Using default voice 1.")
        choice = "1"
    return VOICES[choice][0]


def main() -> None:
    print("=== QUANTIX AI: Voiceover Agent ===")
    latest = get_latest_script()

    if latest:
        print(f"Latest script found: {latest.name}")
        mode = input(
            "Press Enter to use latest script, or type 2 for custom text: "
        ).strip()
    else:
        print("No saved script found in content/.")
        mode = "2"

    if mode == "2":
        spoken_text = input("Enter text to convert to voice: ").strip()
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = VOICE_DIR / f"{timestamp}_custom.mp3"
    else:
        raw_script = latest.read_text(encoding="utf-8")
        spoken_text = extract_spoken_text(raw_script)
        output_path = VOICE_DIR / f"{latest.stem}.mp3"

    if not spoken_text:
        print("No spoken text found. Please check the script or use custom text.")
        return

    print("\n--- TEXT TO SPEAK ---")
    print(spoken_text)
    print("---------------------")

    voice = choose_voice()
    print(f"\nGenerating MP3 with {voice}...")
    asyncio.run(save_voiceover(text=spoken_text, output_path=output_path, voice=voice))

    size_kb = output_path.stat().st_size / 1024
    print(f"Saved safely to: {output_path}")
    print(f"File size: {size_kb:.1f} KB")


if __name__ == "__main__":
    main()
