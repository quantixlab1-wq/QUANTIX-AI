from pathlib import Path
import re
import shutil

from voice.voice_agent import get_latest_script

PROJECT_ROOT = Path(__file__).resolve().parent.parent
UPLOADS_DIR = PROJECT_ROOT / "storage" / "uploads"
DOWNLOADS_DIR = Path.home() / "storage" / "downloads"

HASHTAG_RE = re.compile(r"#[\w\u0900-\u097F]+")
TIMING_RE = re.compile(r"^(\d+:\d+\s*[-–]\s*\d+:\d+)\s*[:\-–]?\s*(.+)$")
END_SCREEN_RE = re.compile(r"\s*end\s+screen\b.*$", re.IGNORECASE)


def _clean_markdown(line: str) -> str:
    """Remove Markdown bullets, heading hashes, and bold/italic markers."""
    text = line.strip()
    text = re.sub(r"^\s*[-*•]\s+", "", text)
    text = re.sub(r"^\s*#+\s+", "", text)
    text = text.replace("**", "").replace("__", "").replace("*", "").replace("`", "")
    return text.strip()


def _detect_section(clean_line: str) -> tuple[str | None, str]:
    """Identify a script section heading and return (section_name, inline_text)."""
    upper = clean_line.upper()

    if upper.startswith("TITLE:"):
        return "title", clean_line.split(":", 1)[1].strip()
    if upper == "TITLE":
        return "title", ""

    if upper.startswith((
        "HOOK:",
        "HOOK ",
        "HOOK(",
        "VOICEOVER:",
        "VOICEOVER ",
        "NARRATOR:",
        "NARRATOR ",
    )):
        return "spoken", ""

    if upper.startswith(("VISUAL SCENE", "VISUALS:", "VISUAL:", "SCENE PROMPTS:")):
        after = clean_line.split(":", 1)[1].strip() if ":" in clean_line else ""
        return "scenes", after

    if upper.startswith(("CAPTION", "HASHTAG", "DESCRIPTION")):
        after = clean_line.split(":", 1)[1].strip() if ":" in clean_line else ""
        return "caption", after

    return None, ""


def _build_image_prompt(scene_desc: str) -> str:
    """Turn a scene description into a copy-ready 9:16 AI image prompt."""
    core = END_SCREEN_RE.sub("", scene_desc).strip() or scene_desc.strip()
    core = core.rstrip(" .,")
    return (
        f"{core}. 9:16 vertical frame, cinematic lighting, rich realistic "
        "details, vivid natural colors, clear focal subject, atmospheric depth, "
        "no text, no watermark."
    )


def _fallback_title(stem: str) -> str:
    """Turn a script filename stem into a readable fallback title."""
    parts = stem.split("_", 2)
    raw = parts[2] if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit() else stem
    return raw.replace("_", " ").strip().title() or "Untitled Short"


def parse_script_metadata(script_text: str, fallback_stem: str) -> dict[str, object]:
    """Extract title, description, hashtags, tags, and scene prompts from a script."""
    section = ""
    title_lines: list[str] = []
    scene_lines: list[str] = []
    caption_lines: list[str] = []

    for raw_line in script_text.splitlines():
        if not raw_line.strip():
            continue
        clean = _clean_markdown(raw_line)
        if not clean or set(clean) <= {"-", "_", "="}:
            continue

        detected, inline_text = _detect_section(clean)
        if detected is not None:
            section = detected
            if inline_text:
                if section == "title":
                    title_lines.append(inline_text)
                elif section == "scenes":
                    scene_lines.append(inline_text)
                elif section == "caption":
                    caption_lines.append(inline_text)
            continue

        if section == "title":
            title_lines.append(clean)
        elif section == "scenes":
            scene_lines.append(clean)
        elif section == "caption":
            caption_lines.append(clean)

    title = " ".join(title_lines).strip() or _fallback_title(fallback_stem)

    seen_tags: set[str] = set()
    hashtags: list[str] = []
    desc_lines: list[str] = []
    for ln in caption_lines:
        for tag in HASHTAG_RE.findall(ln):
            low = tag.lower()
            if low not in seen_tags:
                seen_tags.add(low)
                hashtags.append(tag)
        stripped = HASHTAG_RE.sub("", ln)
        stripped = re.sub(r"[ \t]{2,}", " ", stripped).strip()
        if stripped:
            desc_lines.append(stripped)

    if "#shorts" not in seen_tags:
        hashtags.append("#Shorts")

    description_text = "\n".join(desc_lines).strip()
    hashtag_line = " ".join(hashtags)
    full_description = (
        f"{description_text}\n\n{hashtag_line}" if description_text else hashtag_line
    )
    tags_csv = ", ".join(tag.lstrip("#") for tag in hashtags)

    scenes: list[dict[str, str]] = []
    for idx, line in enumerate(scene_lines, start=1):
        match = TIMING_RE.match(line)
        if match:
            timing = match.group(1).strip()
            desc = match.group(2).strip()
        else:
            timing = f"Scene {idx}"
            desc = line.strip()
        scenes.append({
            "filename": f"{idx:02d}.jpg",
            "timing": timing,
            "description": desc,
            "prompt": _build_image_prompt(desc),
        })

    return {
        "title": title,
        "description": full_description,
        "hashtags": hashtags,
        "tags_csv": tags_csv,
        "scenes": scenes,
    }


def format_upload_pack(meta: dict[str, object], source_name: str) -> str:
    """Format extracted YouTube upload metadata as a clean copy-ready text file."""
    title = str(meta["title"])
    description = str(meta["description"])
    tags_csv = str(meta["tags_csv"])
    scenes = meta["scenes"]
    title_len = len(title)

    lines = [
        "=== QUANTIX AI: YOUTUBE SHORTS UPLOAD PACK ===",
        f"Source script: {source_name}",
        "",
        f"--- TITLE ({title_len} chars; Shorts limit: 100) ---",
        title,
    ]
    if title_len > 100:
        lines.append("Note: Title is over 100 characters — shorten before uploading.")

    lines.extend([
        "",
        "--- DESCRIPTION (paste into YouTube Description) ---",
        description,
        "",
        "--- TAGS (paste into YouTube Studio Tags) ---",
        tags_csv,
        "",
        "--- SCENE IMAGE PROMPTS (save in storage/images/ and re-run pipeline) ---",
    ])

    if isinstance(scenes, list) and scenes:
        for item in scenes:
            lines.extend([
                f"[{item['filename']} | {item['timing']}]",
                f"Scene: {item['description']}",
                f"Prompt: {item['prompt']}",
                "",
            ])
    else:
        lines.extend(["(No visual scene lines found in script.)", ""])

    return "\n".join(lines).rstrip() + "\n"


def create_upload_pack(script_text: str, script_path: Path) -> tuple[str, Path, dict[str, object]]:
    """Generate and save a copy-ready _upload.txt file inside storage/uploads/."""
    meta = parse_script_metadata(script_text=script_text, fallback_stem=script_path.stem)
    pack_text = format_upload_pack(meta=meta, source_name=script_path.name)
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    output_path = UPLOADS_DIR / f"{script_path.stem}_upload.txt"
    output_path.write_text(pack_text, encoding="utf-8")
    return pack_text, output_path, meta


def main() -> None:
    print("=== QUANTIX AI: YouTube Upload Prep ===")
    latest = get_latest_script()
    if not latest:
        print("No saved script found in content/. Run agents.script_agent first.")
        return

    print(f"Latest script: {latest.name}")
    script_text = latest.read_text(encoding="utf-8")
    pack_text, output_path, _ = create_upload_pack(script_text, latest)

    print("\n" + pack_text)
    print(f"Saved safely to: {output_path}")

    if DOWNLOADS_DIR.is_dir():
        ans = input(
            f"Copy {output_path.name} to phone Downloads? (Enter=y, n=no): "
        ).strip().lower() or "y"
        if ans != "n":
            dest_path = DOWNLOADS_DIR / output_path.name
            shutil.copyfile(output_path, dest_path)
            print(f"Copied to Downloads: {dest_path}")
    else:
        print("Downloads folder not linked (~/storage/downloads).")


if __name__ == "__main__":
    main()
