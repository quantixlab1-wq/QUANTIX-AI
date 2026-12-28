from pathlib import Path
import re
import subprocess

PROJECT_ROOT = Path(__file__).resolve().parent.parent
VOICE_DIR = PROJECT_ROOT / "voice"
VIDEO_DIR = PROJECT_ROOT / "video"
SYSTEM_FONTS_DIR = Path("/system/fonts")

BG_COLORS = {
    "1": ("0x0B3D91", "Ocean Blue"),
    "2": ("0x0F172A", "Deep Navy"),
    "3": ("0x14532D", "Forest Green"),
    "4": ("0x18181B", "Dark Charcoal"),
}


def get_latest_audio() -> Path | None:
    """Find the newest .mp3 voiceover inside voice/."""
    if not VOICE_DIR.exists():
        return None
    files = sorted(VOICE_DIR.glob("*.mp3"))
    return files[-1] if files else None


def get_audio_duration(audio_path: Path) -> float:
    """Read audio length in seconds using ffprobe."""
    cmd = [
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(audio_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    duration = float(result.stdout.strip())
    if duration <= 0:
        raise ValueError("Audio duration must be greater than 0 seconds.")
    return duration


def srt_time_to_ass(ts: str) -> str:
    """Convert SRT time (HH:MM:SS,mmm) to ASS time (H:MM:SS.cc)."""
    ts = ts.strip().replace(".", ",")
    hms, ms_str = ts.split(",", 1)
    h, m, s = (int(part) for part in hms.split(":"))
    ms = int(ms_str[:3].ljust(3, "0"))
    total_cs = ((h * 3600 + m * 60 + s) * 1000 + ms + 5) // 10
    ah, rem = divmod(total_cs, 360_000)
    am, rem = divmod(rem, 6_000)
    a_s, cs = divmod(rem, 100)
    return f"{ah}:{am:02d}:{a_s:02d}.{cs:02d}"


def write_ass_from_srt(srt_path: Path, ass_path: Path) -> int:
    """Convert an .srt file into a styled 1080x1920 .ass file for Shorts."""
    raw = srt_path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").strip()
    if not raw:
        return 0

    time_re = re.compile(
        r"^(\d{2}:\d{2}:\d{2}[,.]\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}[,.]\d{3})"
    )
    events: list[str] = []

    for block in re.split(r"\n{2,}", raw):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        time_idx = None
        match = None
        for idx, ln in enumerate(lines):
            found = time_re.match(ln)
            if found:
                time_idx = idx
                match = found
                break
        if time_idx is None or match is None:
            continue
        text_lines = lines[time_idx + 1:]
        if not text_lines:
            continue
        text = r"\N".join(text_lines).replace("{", "(").replace("}", ")")
        start = srt_time_to_ass(match.group(1))
        end = srt_time_to_ass(match.group(2))
        events.append(f"Dialogue: 0,{start},{end},Default,,0,0,0,,{text}")

    if not events:
        return 0

    header = "\n".join([
        "[Script Info]",
        "ScriptType: v4.00+",
        "PlayResX: 1080",
        "PlayResY: 1920",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        "Style: Default,Droid Sans,68,&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,2,100,100,480,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ])
    ass_path.write_text(header + "\n" + "\n".join(events) + "\n", encoding="utf-8")
    return len(events)


def run_ffmpeg(cmd: list[str], cwd: Path | None = None) -> None:
    """Run an FFmpeg command and show a short error message if it fails."""
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if result.returncode != 0:
        lines = result.stderr.strip().splitlines()
        tail = "\n".join(lines[-12:])
        raise RuntimeError(f"FFmpeg failed:\n{tail}")


def _prepare_sub_filter(srt_path: Path | None) -> tuple[str | None, Path | None]:
    """Create a temporary .ass file so Shorts captions scale cleanly at 1080x1920."""
    if not srt_path or not srt_path.is_file():
        return None, None
    tmp_ass = VIDEO_DIR / "_quantix_tmp_subs.ass"
    cue_count = write_ass_from_srt(srt_path, tmp_ass)
    if cue_count == 0:
        if tmp_ass.exists():
            tmp_ass.unlink()
        return None, None
    fonts_opt = f":fontsdir={SYSTEM_FONTS_DIR}" if SYSTEM_FONTS_DIR.is_dir() else ""
    return f"ass={tmp_ass.name}{fonts_opt}", tmp_ass


def build_video_from_color(
    audio_path: Path,
    output_path: Path,
    bg_color: str,
    duration: float,
    srt_path: Path | None = None,
) -> None:
    """Create a 1080x1920 vertical MP4 from a solid color, MP3 audio, and optional .srt."""
    sub_filter, tmp_ass = _prepare_sub_filter(srt_path)
    vf_parts = [sub_filter] if sub_filter else []
    vf_parts.append("format=yuv420p")

    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi",
        "-i", f"color=c={bg_color}:s=1080x1920:r=30:d={duration + 0.5:.3f}",
        "-i", str(audio_path),
        "-vf", ",".join(vf_parts),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
        "-movflags", "+faststart",
        "-shortest",
        str(output_path),
    ]
    try:
        run_ffmpeg(cmd, cwd=VIDEO_DIR if tmp_ass else None)
    finally:
        if tmp_ass and tmp_ass.exists():
            tmp_ass.unlink()


def build_video_from_image(
    audio_path: Path,
    image_path: Path,
    output_path: Path,
    srt_path: Path | None = None,
) -> None:
    """Create a 1080x1920 vertical MP4 from one image, MP3 audio, and optional .srt."""
    sub_filter, tmp_ass = _prepare_sub_filter(srt_path)
    vf_parts = [
        "scale=1080:1920:force_original_aspect_ratio=increase",
        "crop=1080:1920",
    ]
    if sub_filter:
        vf_parts.append(sub_filter)
    vf_parts.append("format=yuv420p")

    cmd = [
        "ffmpeg", "-y",
        "-loop", "1", "-framerate", "30",
        "-i", str(image_path),
        "-i", str(audio_path),
        "-vf", ",".join(vf_parts),
        "-c:v", "libx264", "-tune", "stillimage", "-preset", "veryfast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
        "-movflags", "+faststart",
        "-shortest",
        str(output_path),
    ]
    try:
        run_ffmpeg(cmd, cwd=VIDEO_DIR if tmp_ass else None)
    finally:
        if tmp_ass and tmp_ass.exists():
            tmp_ass.unlink()


def main() -> None:
    print("=== QUANTIX AI: Video Agent (9:16) ===")
    audio_path = get_latest_audio()
    if not audio_path:
        print("No MP3 file found in voice/. Run voice.voice_agent first.")
        return

    duration = get_audio_duration(audio_path)
    print(f"Latest audio: {audio_path.name} ({duration:.2f} sec)")

    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    candidate_srt = audio_path.with_suffix(".srt")
    srt_path: Path | None = None

    if candidate_srt.is_file():
        use_subs = input(
            f"Burn subtitles ({candidate_srt.name}) onto video? (Enter=y, n=no): "
        ).strip().lower() or "y"
        if use_subs != "n":
            srt_path = candidate_srt
    else:
        print("No matching .srt file found (rendering without subtitles).")

    print("\nChoose background type:")
    print("  1. Solid color (fast test, no image needed)")
    print("  2. One image file (auto-fitted to 9:16)")
    mode = input("Option (press Enter for 1): ").strip() or "1"

    output_path = VIDEO_DIR / f"{audio_path.stem}.mp4"
    sub_label = " + subtitles" if srt_path else ""

    if mode == "2":
        raw_img = input("Enter image path (e.g. storage/turtle.jpg): ")
        raw_img = raw_img.strip().strip('"').strip("'")
        image_path = Path(raw_img).expanduser()
        if not raw_img or not image_path.is_file():
            print(f"Image not found: {raw_img}")
            return
        print(f"\nRendering 9:16 MP4 from image + audio{sub_label}...")
        build_video_from_image(audio_path, image_path, output_path, srt_path=srt_path)
    else:
        print("\nChoose background color:")
        for key, (_, label) in BG_COLORS.items():
            print(f"  {key}. {label}")
        c_choice = input("Color number (press Enter for 1): ").strip() or "1"
        if c_choice not in BG_COLORS:
            print("Invalid choice. Using 1 (Ocean Blue).")
            c_choice = "1"
        bg_hex, bg_name = BG_COLORS[c_choice]
        print(f"\nRendering 9:16 MP4 ({bg_name}) + audio{sub_label}...")
        build_video_from_color(audio_path, output_path, bg_hex, duration, srt_path=srt_path)

    size_kb = output_path.stat().st_size / 1024
    print(f"Saved safely to: {output_path}")
    print(f"File size: {size_kb:.1f} KB")


if __name__ == "__main__":
    main()
