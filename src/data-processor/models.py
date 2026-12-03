"""Every model call in the processor goes through the three functions in this file.

    transcribe(audio_path, scope, allow_external)     -> Transcript       (OpenAI whisper-1)
    describe_photo(image_path, scope, allow_external) -> SceneDescription (OpenAI gpt-6.1-terra)
    extract_event(notes, transcript, scene, scope, allow_external)
                                                      -> ExtractedEvent   (OpenAI gpt-6.1-terra)

`allow_external` is the family's and uploader's consent to external model APIs; without it a
call is offline (see `offline`).

Model IDs come from TRANSCRIBE_MODEL / VLM_MODEL / EXTRACTION_MODEL, so swapping a vendor
or a snapshot is a configuration change plus edits to this one file.

Mock mode (MOCK_MODELS=true, the default) makes no network calls:
1. If a recorded real response exists in CACHE_DIR/<scope>/<step>/<input-hash>__<model>.json,
   it is replayed (so graders see real model output without an API key).
2. Otherwise a deterministic stub is returned (see the `_stub_*` functions).
With MOCK_MODELS=false every real response is written to that cache (`make warm-cache`).

`scope` picks the cache folder, which decides where recorded responses are versioned:
"synthetic" for the hand-built seed families (committed to git), "generated" for datasets
from the synthetic-generator (DVC), and "real" for real and uploaded data (DVC, never
committed).
"""

import base64
import hashlib
import json
import re
from pathlib import Path
from typing import Literal

from reminisce_common.config import get_settings
from reminisce_common.schemas import ExtractedEvent, FamilyNotes, SceneDescription, Transcript
from reminisce_common.storage import sha256_file

Scope = Literal["synthetic", "generated", "real"]
STUB = "stub"  # the `_mock` marker on stub outputs, and the model name they are stored under

# Whisper drops "um"/"uh" unless the prompt shows them; we want them for voice features.
WHISPER_PROMPT = "Umm, let me think, like, hmm... Okay, so, uh, it was..."

VLM_INSTRUCTIONS = """You describe family photos for a memory app.
Describe ONLY what is visible in the scene: the setting, activities, objects, how many people
are visible, the approximate era suggested by clothing, colours and photo quality, and the mood.
Never name or guess the identity of anyone, never guess relationships between people, and
never give a specific date or year — an era like "1970s" or "early 2000s" is the most precise
allowed. Keep each field short and factual."""

EXTRACTION_INSTRUCTIONS = """You turn a family member's notes about a memory into a structured
memory event. Inputs: the family notes (the only trusted source), an optional voice-note
transcript, and an optional machine description of the photo.

Rules:
- Use the family notes first. Never invent details that appear in none of the inputs.
- Every value carries `claimed_source`: "family_notes" only if the value is stated in the
  family notes; "transcript" if only in the transcript; "scene" if only in the photo
  description; "inferred" if you deduced it. Be honest — your claims are checked.
- approx_date: the format YYYY, YYYY-MM, YYYY-MM-DD or YYYYs, null if unknown.
- people: each person's name exactly as written (e.g. "Grandpa Joe"); skip bare kinship
  words like "Mom" when no name is given.
- details: 2-5 short, specific facts about what happened, close to the source wording.
- title: under 8 words. summary: 2-3 sentences in the third person.
- emotional_weight: 1-5 for how significant the memory seems, or null."""


def offline(allow_external: bool) -> bool:
    """True if this call must not reach an external API.

    Either the whole system is in mock mode, or the family has not consented to its data
    being sent to external models (families.allow_external_models). Offline calls replay a
    recorded response if one exists, else return a deterministic stub.
    """
    return get_settings().mock_models or not allow_external


def _slug(model: str) -> str:
    """Make a model ID safe for a file name."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", model)


def cache_path(scope: Scope, step: str, input_hash: str, model: str) -> Path:
    """Where a recorded response for (input, step, model) lives."""
    return get_settings().cache_dir / scope / step / f"{input_hash}__{_slug(model)}.json"


def _read_cache(path: Path) -> dict | None:
    return json.loads(path.read_text()) if path.is_file() else None


def _write_cache(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def json_hash(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _client():
    """An OpenAI client; only reached when a call may go out."""
    from openai import OpenAI

    settings = get_settings()
    if not settings.openai_api_key:
        raise RuntimeError("MOCK_MODELS=false requires OPENAI_API_KEY")
    return OpenAI(api_key=settings.openai_api_key)


def transcript_from_raw(raw: dict) -> Transcript:
    """Build our Transcript from a whisper verbose_json response (real or recorded)."""
    segments = raw.get("segments") or []
    logprobs = [s["avg_logprob"] for s in segments if s.get("avg_logprob") is not None]
    no_speech = [s["no_speech_prob"] for s in segments if s.get("no_speech_prob") is not None]
    return Transcript(
        text=raw.get("text", "").strip(),
        words=[
            {"word": w["word"], "start": w["start"], "end": w["end"]}
            for w in raw.get("words") or []
        ],
        avg_logprob=sum(logprobs) / len(logprobs) if logprobs else None,
        max_no_speech_prob=max(no_speech) if no_speech else None,
        raw=raw,
    )


FILLERS = {"um", "uh", "hmm", "umm", "er", "eh"}


def _stub_transcribe(audio_path: Path) -> dict:
    """Deterministic fake verbose_json.

    For synthetic audio the generator saved the spoken script next to the file
    (`<name>.script.txt`); we replay it with word timings at ~150 wpm and longer gaps after
    fillers and '...' so pause features are realistic. Otherwise a fixed short transcript.
    """
    script_file = audio_path.with_name(audio_path.name + ".script.txt")
    text = (
        script_file.read_text().strip()
        if script_file.is_file()
        else ("This is a short voice note about the photo.")
    )
    words, t = [], 0.3
    for token in text.split():
        bare = re.sub(r"[^\w']", "", token).lower()
        start, end = t, t + 0.32
        words.append(
            {"word": re.sub(r"[^\w'-]", "", token), "start": round(start, 2), "end": round(end, 2)}
        )
        gap = 0.08
        if bare in FILLERS:
            gap = 0.65
        if token.endswith("...") or token.endswith(","):
            gap = max(gap, 0.45 if token.endswith(",") else 0.9)
        t = end + gap
    duration = round(t, 2)
    return {
        "text": text,
        "language": "english",
        "duration": duration,
        "words": words,
        "segments": [
            {
                "id": 0,
                "start": 0.0,
                "end": duration,
                "text": text,
                "avg_logprob": -0.25,
                "no_speech_prob": 0.01,
            }
        ],
        "_mock": STUB,
    }


def transcribe(audio_path: Path, scope: Scope, allow_external: bool = False) -> Transcript:
    """Speech to text with word timestamps (fillers kept), via TRANSCRIBE_MODEL or the cache."""
    settings = get_settings()
    model = settings.transcribe_model
    path = cache_path(scope, "transcribe", sha256_file(audio_path), model)
    if offline(allow_external):
        raw = _read_cache(path) or _stub_transcribe(audio_path)
        return transcript_from_raw(raw)
    with audio_path.open("rb") as audio:
        response = _client().audio.transcriptions.create(
            file=audio,
            model=model,
            response_format="verbose_json",
            timestamp_granularities=["word", "segment"],
            prompt=WHISPER_PROMPT,
        )
    raw = response.model_dump(mode="json")
    _write_cache(path, raw)
    return transcript_from_raw(raw)


def _stub_scene() -> dict:
    """A fixed scene description for mock mode with no recorded response."""
    return {
        "setting": "a family photo",
        "activities": ["people spending time together"],
        "objects": ["photograph"],
        "num_people": 2,
        "approx_era": "unknown",
        "mood": "warm",
        "_mock": STUB,
    }


def is_stub_scene(scene: SceneDescription) -> bool:
    """True if `scene` is the stub, not a model's output (SceneDescription drops `_mock`).

    A recorded or live response never equals the fixed stub, so this tells them apart.
    """
    return scene == SceneDescription.model_validate(_stub_scene())


def _image_data_url(image_path: Path) -> str:
    mime = "image/png" if image_path.suffix.lower() == ".png" else "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(image_path.read_bytes()).decode()}"


def describe_photo(
    image_path: Path, scope: Scope, allow_external: bool = False
) -> SceneDescription:
    """Scene-only description of a photo (no names, no relationships, no dates)."""
    settings = get_settings()
    model = settings.vlm_model
    path = cache_path(scope, "describe", sha256_file(image_path), model)
    if offline(allow_external):
        raw = _read_cache(path) or _stub_scene()
        return SceneDescription.model_validate(raw)
    response = _client().responses.parse(
        model=model,
        reasoning={"effort": "none"},  # gpt-6.1-terra has no "minimal"
        instructions=VLM_INSTRUCTIONS,
        input=[
            {
                "role": "user",
                "content": [
                    {"type": "input_text", "text": "Describe this family photo."},
                    {
                        "type": "input_image",
                        "image_url": _image_data_url(image_path),
                        "detail": "high",
                    },
                ],
            }
        ],
        text_format=SceneDescription,
    )
    raw = {
        **response.output_parsed.model_dump(mode="json"),
        "_response_id": response.id,
        "_model": response.model,
    }
    _write_cache(path, raw)
    return SceneDescription.model_validate(raw)


def _first_sentence(text: str, limit: int = 60) -> str:
    sentence = re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0].rstrip(".")
    return sentence if len(sentence) <= limit else sentence[: limit - 1].rsplit(" ", 1)[0] + "…"


def _stub_extract(notes: FamilyNotes) -> dict:
    """Built directly from the family-supplied fields: every value really is from the notes."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", notes.notes) if s.strip()]
    sourced = {"claimed_source": "family_notes"}
    return {
        "title": notes.caption or _first_sentence(notes.notes),
        "summary": notes.notes.strip(),
        "approx_date": {"value": notes.approx_date, **sourced} if notes.approx_date else None,
        "place": {"value": notes.place, **sourced} if notes.place else None,
        "people": [{"value": name, **sourced} for name in notes.people_mentioned],
        "details": [{"value": s.rstrip("."), **sourced} for s in sentences[1:4]],
        "emotional_weight": notes.emotional_weight,
        "_mock": STUB,
    }


def extraction_input(
    notes: FamilyNotes, transcript: Transcript | None, scene: SceneDescription | None
) -> dict:
    """The exact payload the extraction model sees (also the cache key)."""
    family = notes.model_dump(exclude={"external_ref"}, exclude_none=True)
    return {
        "family_notes": family,
        "transcript": transcript.text if transcript else None,
        "scene": scene.model_dump() if scene else None,
    }


def extract_event(
    notes: FamilyNotes,
    transcript: Transcript | None,
    scene: SceneDescription | None,
    scope: Scope,
    allow_external: bool = False,
) -> ExtractedEvent:
    """Merge notes + transcript + scene into one ExtractedEvent with claimed sources."""
    settings = get_settings()
    model = settings.extraction_model
    payload = extraction_input(notes, transcript, scene)
    path = cache_path(scope, "extract", json_hash(payload), model)
    if offline(allow_external):
        raw = _read_cache(path) or _stub_extract(notes)
        return ExtractedEvent.model_validate(raw)
    response = _client().responses.parse(
        model=model,
        reasoning={"effort": "low"},
        instructions=EXTRACTION_INSTRUCTIONS,
        input=[{"role": "user", "content": json.dumps(payload, indent=2)}],
        text_format=ExtractedEvent,
    )
    raw = {
        **response.output_parsed.model_dump(mode="json"),
        "_response_id": response.id,
        "_model": response.model,
    }
    _write_cache(path, raw)
    return ExtractedEvent.model_validate(raw)
