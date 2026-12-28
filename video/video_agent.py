from pathlib import Path
import subprocess

PROJECT_ROOT = Path(__file__).resolve().parent.parent
VOICE_DIR = PROJECT_ROOT / "voice"
VIDEO_DIR = PROJECT_ROOT / "video"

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


def run_ffmpeg(cmd: list[str]) -> None:
    """Run an FFmpeg command and show a short error message if it fails."""
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        lines = result.stderr.strip().splitlines()
        tail = "\n".join(lines[-12:])
        raise RuntimeError(f"FFmpeg failed:\n{tail}")


def build_video_from_color(
    audio_path: Path,
    output_path: Path,
    bg_color: str,
    duration: float,
) -> None:
    """Create a 1080x1920 vertical MP4 from a solid color and MP3 audio."""
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi",
        "-i", f"color=c={bg_color}:s=1080x1920:r=30:d={duration + 0.5:.3f}",
        "-i", str(audio_path),
        "-vf", "format=yuv420p",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
        "-movflags", "+faststart",
        "-shortest",
        str(output_path),
    ]
    run_ffmpeg(cmd)


def build_video_from_image(
    audio_path: Path,
    image_path: Path,
    output_path: Path,
) -> None:
    """Create a 1080x1920 vertical MP4 from one image and MP3 audio."""
    cmd = [
        "ffmpeg", "-y",
        "-loop", "1", "-framerate", "30",
        "-i", str(image_path),
        "-i", str(audio_path),
        "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,format=yuv420p",
        "-c:v", "libx264", "-tune", "stillimage", "-preset", "veryfast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
        "-movflags", "+faststart",
        "-shortest",
        str(output_path),
    ]
    run_ffmpeg(cmd)


def main() -> None:
    print("=== QUANTIX AI: Video Agent (9:16) ===")
    audio_path = get_latest_audio()
    if not audio_path:
        print("No MP3 file found in voice/. Run voice.voice_agent first.")
        return

    duration = get_audio_duration(audio_path)
    print(f"Latest audio: {audio_path.name} ({duration:.2f} sec)")

    print("\nChoose background type:")
    print("  1. Solid color (fast test, no image needed)")
    print("  2. One image file (auto-fitted to 9:16)")
    mode = input("Option (press Enter for 1): ").strip() or "1"

    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    output_path = VIDEO_DIR / f"{audio_path.stem}.mp4"

    if mode == "2":
        raw_img = input("Enter image path (e.g. storage/turtle.jpg): ")
        raw_img = raw_img.strip().strip('"').strip("'")
        image_path = Path(raw_img).expanduser()
        if not raw_img or not image_path.is_file():
            print(f"Image not found: {raw_img}")
            return
        print("\nRendering 9:16 MP4 from image + audio...")
        build_video_from_image(audio_path, image_path, output_path)
    else:
        print("\nChoose background color:")
        for key, (_, label) in BG_COLORS.items():
            print(f"  {key}. {label}")
        c_choice = input("Color number (press Enter for 1): ").strip() or "1"
        if c_choice not in BG_COLORS:
            print("Invalid choice. Using 1 (Ocean Blue).")
            c_choice = "1"
        bg_hex, bg_name = BG_COLORS[c_choice]
        print(f"\nRendering 9:16 MP4 ({bg_name}) + audio...")
        build_video_from_color(audio_path, output_path, bg_hex, duration)

    size_kb = output_path.stat().st_size / 1024
    print(f"Saved safely to: {output_path}")
    print(f"File size: {size_kb:.1f} KB")


if __name__ == "__main__":
    main()
