# /// script
# requires-python = ">=3.12"
# dependencies = ["openai==3.35.1", "pillow==13.0.0"]
# ///
"""Generate the synthetic photos and voice notes described in data/synthetic/families/*/family.json.

Run on the host with `make synthetic-media` (uses OPENAI_API_KEY from your shell or .env).

- Photos: OpenAI image model (IMAGE_GEN_MODEL), one fixed prompt per upload, saved as JPEG.
- Voice notes: OpenAI TTS (TTS_MODEL). Each family member who speaks has their own voice
  (the `voice` field in family.json), so there are 9 distinct voices across the three families.
  Each script is also saved as `<file>.script.txt`, which mock-mode transcription replays.

Files that already exist are skipped, so the script is safe to re-run. Without a key it
falls back to deterministic Pillow placeholder images and skips audio.
"""

import base64
import io
import json
import os
import sys
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
FAMILIES = ROOT / "data" / "synthetic" / "families"
PHOTO_SIZE = 768
TTS_INSTRUCTIONS = (
    "Speak casually, like a family member leaving a voice memo about an old photo. "
    "Keep the natural hesitations, fillers and pauses exactly as written."
)


def load_dotenv(path: Path) -> None:
    """Load KEY=VALUE lines from .env without overriding variables already set in the shell."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            if value and not os.environ.get(key.strip()):
                os.environ[key.strip()] = value.strip()


def iter_uploads():
    """Yield (family_dir, family, upload) for every upload in every family.json."""
    for family_file in sorted(FAMILIES.glob("*/family.json")):
        family = json.loads(family_file.read_text())
        for memory in family["memories"]:
            for upload in memory["uploads"]:
                yield family_file.parent, family, upload


def save_jpeg(png_bytes: bytes, dest: Path) -> None:
    """Downscale an image to PHOTO_SIZE and save it as a reasonably small JPEG."""
    image = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    image.thumbnail((PHOTO_SIZE, PHOTO_SIZE))
    dest.parent.mkdir(parents=True, exist_ok=True)
    image.save(dest, "JPEG", quality=85, optimize=True)


def placeholder_photo(caption: str, dest: Path) -> None:
    """Deterministic placeholder: the caption on a colour derived from the caption text."""
    seed = sum(caption.encode())
    color = (80 + seed % 120, 80 + (seed * 7) % 120, 80 + (seed * 13) % 120)
    image = Image.new("RGB", (PHOTO_SIZE, PHOTO_SIZE), color)
    draw = ImageDraw.Draw(image)
    draw.multiline_text((40, 320), "\n".join(textwrap.wrap(caption, 28)), fill="white")
    dest.parent.mkdir(parents=True, exist_ok=True)
    image.save(dest, "JPEG", quality=85)


def main() -> int:
    """Generate every missing photo and voice note."""
    load_dotenv(ROOT / ".env")
    api_key = os.environ.get("OPENAI_API_KEY", "")
    image_model = os.environ.get("IMAGE_GEN_MODEL", "")
    tts_model = os.environ.get("TTS_MODEL", "")
    client = None
    if api_key:
        if not image_model or not tts_model:
            print("Set IMAGE_GEN_MODEL and TTS_MODEL (see .env.example).", file=sys.stderr)
            return 1
        from openai import OpenAI

        client = OpenAI(api_key=api_key)
    else:
        print("OPENAI_API_KEY not set: writing placeholder photos and skipping audio.")

    voices = {}
    for family_dir, family, upload in iter_uploads():
        voices.update({p["name"]: p.get("voice") for p in family["people"]})

        photo = family_dir / upload["photo"]["file"]
        if not photo.exists():
            if client:
                print(f"image  {photo.relative_to(ROOT)}")
                result = client.images.generate(
                    model=image_model,
                    prompt=upload["photo"]["prompt"],
                    size="1024x1024",
                    quality="medium",
                    n=1,
                )
                save_jpeg(base64.b64decode(result.data[0].b64_json), photo)
            else:
                placeholder_photo(upload["caption"], photo)

        note = upload.get("voice_note")
        if not note:
            continue
        audio = family_dir / note["file"]
        script_file = audio.with_name(audio.name + ".script.txt")
        script_file.write_text(note["script"] + "\n")
        if audio.exists() or not client:
            continue
        voice = voices.get(note["speaker"])
        if not voice:
            print(f"No voice set for speaker {note['speaker']}", file=sys.stderr)
            return 1
        print(f"speech {audio.relative_to(ROOT)} ({voice})")
        speech = client.audio.speech.create(
            model=tts_model,
            voice=voice,
            input=note["script"],
            instructions=TTS_INSTRUCTIONS,
            response_format="mp3",
        )
        audio.write_bytes(speech.content)
    print("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
