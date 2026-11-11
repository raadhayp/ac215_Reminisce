"""Step 3, media: a photo for every upload and a voice note where one is planned.

Works on any folder of families (<root>/families/<id>/family.json), so it serves both a
generated dataset and the hand-built seed families (`make synthetic-media`).

- Real mode: photos from IMAGE_GEN_MODEL (1024x1024, medium quality, the M2 settings, saved
  as a 768px JPEG) and speech from TTS_MODEL, one distinct voice per speaker.
- Mock mode: deterministic Pillow placeholder photos and a short silent WAV.
Every voice note also gets `<file>.script.txt`, which mock transcription replays.
Existing files are never regenerated, so re-running is free.
"""

import base64
import io
import json
import textwrap
import wave
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw

from generator.config import Prices
from generator.cost import estimate_media, guard
from generator.settings import GeneratorSettings, openai_client

PHOTO_SIZE = 768
TTS_INSTRUCTIONS = (
    "Speak casually, like a family member leaving a voice memo about an old photo. "
    "Keep the natural hesitations, fillers and pauses exactly as written."
)


@dataclass
class MediaJob:
    family_dir: Path
    upload: dict
    voices: dict[str, str | None]


def find_jobs(root: Path) -> list[MediaJob]:
    """Every upload in every family.json under root/families."""
    jobs = []
    for family_file in sorted((root / "families").glob("*/family.json")):
        family = json.loads(family_file.read_text())
        voices = {p["name"]: p.get("voice") for p in family["people"]}
        for memory in family["memories"]:
            for upload in memory["uploads"]:
                jobs.append(MediaJob(family_file.parent, upload, voices))
    return jobs


def placeholder_photo(caption: str, dest: Path) -> None:
    """Deterministic placeholder: the caption on a colour derived from the caption text."""
    seed = sum(caption.encode())
    color = (80 + seed % 120, 80 + (seed * 7) % 120, 80 + (seed * 13) % 120)
    image = Image.new("RGB", (PHOTO_SIZE, PHOTO_SIZE), color)
    draw = ImageDraw.Draw(image)
    draw.multiline_text((40, 320), "\n".join(textwrap.wrap(caption, 28)), fill="white")
    dest.parent.mkdir(parents=True, exist_ok=True)
    image.save(dest, "JPEG", quality=85)


def placeholder_audio(dest: Path, seconds: float = 1.0, rate: int = 16000) -> None:
    """A short silent mono WAV (stdlib only, byte-identical every time)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(dest), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(b"\x00\x00" * int(seconds * rate))


def save_jpeg(png_bytes: bytes, dest: Path) -> None:
    """Downscale a generated image to PHOTO_SIZE and save it as a JPEG."""
    image = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    image.thumbnail((PHOTO_SIZE, PHOTO_SIZE))
    dest.parent.mkdir(parents=True, exist_ok=True)
    image.save(dest, "JPEG", quality=85, optimize=True)


def make_media(
    root: Path,
    settings: GeneratorSettings,
    prices: Prices | None,
    max_cost_usd: float,
    *,
    yes: bool = False,
    client=None,
) -> dict:
    """Create every missing photo and voice note; returns counts for the report."""
    jobs = find_jobs(root)
    missing_photos = [j for j in jobs if not (j.family_dir / j.upload["photo"]["file"]).exists()]
    missing_voice = [
        j
        for j in jobs
        if j.upload.get("voice_note")
        and not (j.family_dir / j.upload["voice_note"]["file"]).exists()
    ]
    real = not settings.mock_models
    counts = {
        "photos": 0,
        "voice_notes": 0,
        "skipped_audio": 0,
        "tts_chars": 0,
        "estimate_usd": 0.0,
        "actual_usd": 0.0,
    }
    if real and (missing_photos or missing_voice):
        if prices is None:
            raise ValueError("real media needs prices from a config (--config)")
        chars = sum(len(j.upload["voice_note"]["script"]) for j in missing_voice)
        counts["estimate_usd"] = round(estimate_media(prices, len(missing_photos), chars), 4)
        guard("media", counts["estimate_usd"], max_cost_usd, yes)
        client = client or openai_client(settings)

    for job in jobs:
        note = job.upload.get("voice_note")
        if note:  # always refresh the script: mock transcription replays it
            audio = job.family_dir / note["file"]
            audio.parent.mkdir(parents=True, exist_ok=True)
            audio.with_name(audio.name + ".script.txt").write_text(note["script"] + "\n")

    for job in missing_photos:
        dest = job.family_dir / job.upload["photo"]["file"]
        if real:
            result = client.images.generate(
                model=settings.image_gen_model,
                prompt=job.upload["photo"]["prompt"],
                size="1024x1024",
                quality="medium",
                n=1,
            )
            save_jpeg(base64.b64decode(result.data[0].b64_json), dest)
        else:
            placeholder_photo(job.upload["caption"], dest)
        counts["photos"] += 1

    for job in missing_voice:
        note = job.upload["voice_note"]
        dest = job.family_dir / note["file"]
        if real:
            voice = job.voices.get(note["speaker"])
            if not voice:
                raise ValueError(f"no voice set for speaker {note['speaker']}")
            speech = client.audio.speech.create(
                model=settings.tts_model,
                voice=voice,
                input=note["script"],
                instructions=TTS_INSTRUCTIONS,
                response_format="mp3",
            )
            dest.write_bytes(speech.content)
            counts["tts_chars"] += len(note["script"])
        elif dest.suffix == ".wav":
            placeholder_audio(dest)
        else:  # e.g. a seed family's .mp3 in mock mode: cannot fake an mp3 without an encoder
            counts["skipped_audio"] += 1
            continue
        counts["voice_notes"] += 1
    if real and prices is not None:
        paid_photos = counts["photos"]
        counts["actual_usd"] = round(estimate_media(prices, paid_photos, counts["tts_chars"]), 4)
    return counts
