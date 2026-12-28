import asyncio
from pathlib import Path
import shutil

from agents.script_agent import create_short_script
from video.video_agent import (
    BG_COLORS,
    IMAGES_DIR,
    VIDEO_DIR,
    build_video_from_color,
    build_video_from_image,
    build_video_from_slideshow,
    get_audio_duration,
    get_images_from_dir,
)
from voice.voice_agent import (
    VOICE_DIR,
    choose_voice,
    extract_spoken_text,
    get_latest_script,
    save_voiceover,
)
from youtube.upload_prep import create_upload_pack

DOWNLOADS_DIR = Path.home() / "storage" / "downloads"


def ask_seconds(default: int = 30) -> int:
    """Ask for target script length in seconds and validate input."""
    raw = input(f"Target length in seconds (press Enter for {default}): ").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        print(f"Not a valid number. Using {default} seconds.")
        return default
    if value < 10 or value > 120:
        print(f"Please keep length between 10 and 120 seconds. Using {default} seconds.")
        return default
    return value


def get_script_step() -> tuple[str, Path] | None:
    """Step 1: Generate a new Gemini script or reuse the latest saved script."""
    latest = get_latest_script()
    print("\n[Step 1/5] Script")
    if latest:
        print(f"Latest saved script: {latest.name}")
        print("  1. Generate a new script with Gemini")
        print("  2. Reuse latest saved script (no API call)")
        choice = input("Script option (press Enter for 1): ").strip() or "1"
    else:
        print("No saved script found yet. Generating a new script with Gemini.")
        choice = "1"

    if choice == "2" and latest:
        script_text = latest.read_text(encoding="utf-8")
        print(f"Using saved script: {latest.name}")
        return script_text, latest

    topic = input("Enter video topic: ").strip()
    if not topic:
        print("No topic entered. Stopping.")
        return None

    language = input("Language (press Enter for Simple English): ").strip() or "Simple English"
    seconds = ask_seconds(default=30)

    print("\nGenerating script with Gemini...")
    script_text, script_path = create_short_script(
        topic=topic,
        language=language,
        seconds=seconds,
    )
    print("\n--- GENERATED SCRIPT ---")
    print(script_text)
    print("------------------------")
    print(f"Saved script to: {script_path}")
    return script_text, script_path


def build_voice_step(script_text: str, script_path: Path) -> tuple[Path, Path | None, float] | None:
    """Step 2: Create MP3 voiceover and matching .srt captions."""
    print("\n[Step 2/5] Voiceover + Subtitles")
    spoken_text = extract_spoken_text(script_text)
    if not spoken_text:
        print("Could not find spoken HOOK/VOICEOVER lines in the script. Stopping.")
        return None

    print("\n--- TEXT TO SPEAK ---")
    print(spoken_text)
    print("---------------------")

    voice = choose_voice()
    audio_path = VOICE_DIR / f"{script_path.stem}.mp3"

    print(f"\nGenerating MP3 + subtitles with {voice}...")
    audio_path, srt_path = asyncio.run(
        save_voiceover(text=spoken_text, output_path=audio_path, voice=voice)
    )
    duration = get_audio_duration(audio_path)
    audio_kb = audio_path.stat().st_size / 1024
    print(f"Saved audio: {audio_path} ({duration:.2f} sec, {audio_kb:.1f} KB)")
    if srt_path and srt_path.is_file():
        print(f"Saved subtitles: {srt_path}")
    else:
        print("No subtitle timings returned (video will render without subtitles).")
        srt_path = None
    return audio_path, srt_path, duration


def build_video_step(
    audio_path: Path,
    srt_path: Path | None,
    duration: float,
    output_stem: str,
) -> Path | None:
    """Step 3: Render the 9:16 vertical MP4 video."""
    print("\n[Step 3/5] Render 9:16 Video")
    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)

    use_srt: Path | None = None
    if srt_path and srt_path.is_file():
        ans = input(
            f"Burn subtitles ({srt_path.name}) onto video? (Enter=y, n=no): "
        ).strip().lower() or "y"
        if ans != "n":
            use_srt = srt_path

    existing_images = get_images_from_dir(IMAGES_DIR)
    default_mode = "3" if existing_images else "1"
    img_hint = f"{len(existing_images)} image(s) ready" if existing_images else "folder empty"

    print("\nChoose background type:")
    print("  1. Solid color (fast test, no image needed)")
    print("  2. One image file (auto-fitted to 9:16)")
    print(f"  3. Multi-image slideshow ({img_hint} in storage/images)")
    mode = input(f"Option (press Enter for {default_mode}): ").strip() or default_mode

    output_path = VIDEO_DIR / f"{output_stem}.mp4"
    sub_label = " + subtitles" if use_srt else ""

    if mode == "2":
        raw_img = input("Enter image path (e.g. storage/images/scene_1.jpg): ")
        raw_img = raw_img.strip().strip('"').strip("'")
        image_path = Path(raw_img).expanduser()
        if not raw_img or not image_path.is_file():
            print(f"Image not found: {raw_img}")
            return None
        print(f"\nRendering 9:16 MP4 from image + audio{sub_label}...")
        build_video_from_image(audio_path, image_path, output_path, srt_path=use_srt)
    elif mode == "3":
        raw_dir = input(
            "Enter image folder path (press Enter for storage/images): "
        ).strip().strip('"').strip("'")
        image_dir = Path(raw_dir).expanduser() if raw_dir else IMAGES_DIR
        images = get_images_from_dir(image_dir)
        if not images:
            print(f"No images (.jpg, .jpeg, .png, .webp) found in: {image_dir}")
            print("Add 2 or more images to storage/images/ and run again.")
            return None
        max_slides = max(1, int(duration * 2))
        if len(images) > max_slides:
            print(
                f"Too many images ({len(images)}) for {duration:.2f} sec audio "
                f"(max {max_slides} images)."
            )
            return None

        per_slide = duration / len(images)
        print(f"\nFound {len(images)} images (~{per_slide:.2f} sec each):")
        for idx, img in enumerate(images, start=1):
            print(f"  {idx}. {img.name}")

        motion_input = input(
            "Add gentle zoom motion? (Enter=y, n=static): "
        ).strip().lower() or "y"
        use_motion = motion_input != "n"
        motion_label = " + zoom" if use_motion else ""
        print(f"\nRendering 9:16 slideshow ({len(images)} images){motion_label} + audio{sub_label}...")
        build_video_from_slideshow(
            audio_path,
            images,
            output_path,
            duration,
            srt_path=use_srt,
            motion=use_motion,
        )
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
        build_video_from_color(audio_path, output_path, bg_hex, duration, srt_path=use_srt)

    size_kb = output_path.stat().st_size / 1024
    print(f"Saved video: {output_path} ({size_kb:.1f} KB)")
    return output_path


def build_upload_prep_step(script_text: str, script_path: Path) -> Path:
    """Step 4: Save copy-ready YouTube metadata and 9:16 scene image prompts."""
    print("\n[Step 4/5] YouTube Upload Prep")
    _, upload_path, meta = create_upload_pack(script_text, script_path)
    scenes = meta["scenes"]
    scene_count = len(scenes) if isinstance(scenes, list) else 0
    print(f"Title: {meta['title']}")
    print(f"Hashtags: {' '.join(meta['hashtags'])}")
    print(f"Scene image prompts: {scene_count}")
    print(f"Saved upload pack: {upload_path}")
    return upload_path


def copy_to_downloads_step(video_path: Path, upload_path: Path | None = None) -> None:
    """Step 5: Optionally copy the finished MP4 and upload pack to phone Downloads."""
    print("\n[Step 5/5] Save to Downloads")
    if not DOWNLOADS_DIR.is_dir():
        print("Downloads folder not linked yet (~/storage/downloads).")
        print("Run 'termux-setup-storage' once if you want auto-copy to Downloads.")
        return

    label = (
        f"{video_path.name} and {upload_path.name}"
        if upload_path and upload_path.is_file()
        else video_path.name
    )
    ans = input(
        f"Copy {label} to phone Downloads? (Enter=y, n=no): "
    ).strip().lower() or "y"
    if ans == "n":
        print("Skipped copying to Downloads.")
        return

    dest_video = DOWNLOADS_DIR / video_path.name
    shutil.copyfile(video_path, dest_video)
    size_kb = dest_video.stat().st_size / 1024
    print(f"Copied video: {dest_video} ({size_kb:.1f} KB)")

    if upload_path and upload_path.is_file():
        dest_upload = DOWNLOADS_DIR / upload_path.name
        shutil.copyfile(upload_path, dest_upload)
        print(f"Copied upload pack: {dest_upload}")


def main() -> None:
    print("=== QUANTIX AI: One-Command Shorts Pipeline ===")
    try:
        script_result = get_script_step()
        if not script_result:
            return
        script_text, script_path = script_result

        voice_result = build_voice_step(script_text, script_path)
        if not voice_result:
            return
        audio_path, srt_path, duration = voice_result

        video_path = build_video_step(
            audio_path=audio_path,
            srt_path=srt_path,
            duration=duration,
            output_stem=script_path.stem,
        )
        if not video_path:
            return

        upload_path = build_upload_prep_step(script_text, script_path)
        copy_to_downloads_step(video_path, upload_path=upload_path)
        print("\nDone! Your 9:16 Short and upload pack are ready.")
    except KeyboardInterrupt:
        print("\nStopped by user.")
    except Exception as exc:
        print(f"\nError: {exc}")


if __name__ == "__main__":
    main()
