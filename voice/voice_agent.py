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


def format_srt_time(ticks: int) -> str:
    """Convert edge-tts 100ns ticks into SRT time (HH:MM:SS,mmm)."""
    total_ms = max(0, round(ticks / 10_000))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, ms = divmod(rem, 1_000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{ms:03d}"


def build_grouped_srt(
    words: list[tuple[int, int, str]],
    max_words: int = 4,
    max_chars: int = 24,
    pause_ticks: int = 3_500_000,
) -> str:
    """Group word timings into short 3-4 word YouTube Shorts captions."""
    clean_words = [(off, dur, txt.strip()) for off, dur, txt in words if txt.strip()]
    if not clean_words:
        return ""

    cues: list[tuple[int, int, str]] = []
    group: list[tuple[int, int, str]] = []

    def flush() -> None:
        if not group:
            return
        start = group[0][0]
        end = group[-1][0] + max(group[-1][1], 1_000_000)
        caption = " ".join(item[2] for item in group)
        cues.append((start, end, caption))
        group.clear()

    for off, dur, txt in clean_words:
        if group:
            prev_end = group[-1][0] + max(group[-1][1], 0)
            gap = off - prev_end
            new_len = sum(len(item[2]) for item in group) + len(group) + len(txt)
            if gap >= pause_ticks or len(group) >= max_words or new_len > max_chars:
                flush()
        group.append((off, dur, txt))
        if txt.endswith((".", "!", "?", ";")):
            flush()
    flush()

    blocks: list[str] = []
    for idx, (start, end, caption) in enumerate(cues, start=1):
        if idx < len(cues):
            next_start = cues[idx][0]
            if next_start > start and end > next_start:
                end = next_start
        if end <= start:
            end = start + 1_000_000
        blocks.append(
            f"{idx}\n{format_srt_time(start)} --> {format_srt_time(end)}\n{caption}\n"
        )
    return "\n".join(blocks).strip() + ("\n" if blocks else "")


async def _stream_audio_and_subs(
    text: str,
    output_path: Path,
    voice: str,
    rate: str,
    boundary: str,
) -> tuple[list[tuple[int, int, str]], str]:
    """Stream MP3 audio and collect word/sentence timing events."""
    communicate = edge_tts.Communicate(
        text=text,
        voice=voice,
        rate=rate,
        boundary=boundary,
    )
    submaker = edge_tts.SubMaker()
    words: list[tuple[int, int, str]] = []

    with output_path.open("wb") as audio_file:
        async for chunk in communicate.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                audio_file.write(chunk["data"])
            elif ctype == "WordBoundary":
                words.append((
                    int(chunk.get("offset", 0)),
                    int(chunk.get("duration", 0)),
                    str(chunk.get("text", "")),
                ))
            elif ctype == "SentenceBoundary":
                submaker.feed(chunk)

    return words, submaker.get_srt()


async def save_voiceover(
    text: str,
    output_path: Path,
    voice: str,
    rate: str = "+0%",
) -> tuple[Path, Path | None]:
    """Generate an MP3 file and matching .srt subtitles using edge-tts."""
    VOICE_DIR.mkdir(parents=True, exist_ok=True)
    words, fallback_srt = await _stream_audio_and_subs(
        text=text,
        output_path=output_path,
        voice=voice,
        rate=rate,
        boundary="WordBoundary",
    )

    srt_text = build_grouped_srt(words) if words else fallback_srt.strip()
    if not srt_text:
        print("No word timing returned; retrying once with sentence subtitles...")
        _, fallback_srt = await _stream_audio_and_subs(
            text=text,
            output_path=output_path,
            voice=voice,
            rate=rate,
            boundary="SentenceBoundary",
        )
        srt_text = fallback_srt.strip()

    srt_path: Path | None = None
    if srt_text:
        srt_path = output_path.with_suffix(".srt")
        if not srt_text.endswith("\n"):
            srt_text += "\n"
        srt_path.write_text(srt_text, encoding="utf-8")

    return output_path, srt_path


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
    print(f"\nGenerating MP3 + subtitles with {voice}...")
    output_path, srt_path = asyncio.run(
        save_voiceover(text=spoken_text, output_path=output_path, voice=voice)
    )

    size_kb = output_path.stat().st_size / 1024
    print(f"Saved audio safely to: {output_path}")
    print(f"Audio file size: {size_kb:.1f} KB")
    if srt_path:
        print(f"Saved subtitles safely to: {srt_path}")
    else:
        print("Warning: No subtitle timings were returned for this voice.")


if __name__ == "__main__":
    main()
