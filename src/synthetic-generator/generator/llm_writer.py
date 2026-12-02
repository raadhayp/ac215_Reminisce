"""The LLM writer (MOCK_MODELS=false): one structured-output call per family.

The call goes to the family's writer provider (generator/writers: OpenAI, Anthropic or
Gemini). The model receives the family's spec (people, memories, dates, places, who uploads
what, and each uploader's persona) and returns prose only, in the narrow WrittenFamily schema.
Code already fixed every structured field, so the model cannot change who was there or when.

Every response is cached under <cache-dir>/<sha256(spec + feedback + prompt version + model)>.json,
so re-running the same config costs nothing and gives the same text.
"""

import hashlib
import json
from pathlib import Path

from generator import writers
from generator.personas import describe
from generator.settings import GeneratorSettings
from generator.specs import FamilySpec, WrittenFamily

# Bump when the instructions change, so old cached responses are not reused.
PROMPT_VERSION = "writer-v1"

INSTRUCTIONS = """You write realistic, varied family memories for a synthetic test dataset.
You get one family's plan as JSON: its people and, for every memory, one or more uploads
with the uploader, date, place, people mentioned, theme and life period. Write prose for
every upload, in the same order, keeping each memory_key.

For each upload:
- caption: 2-7 words, like a photo album label. Do not copy the notes.
- notes: 40-110 words in the uploader's own voice (first person where natural), as a relative
  would type them into a memory app. Name at least one of the people mentioned, exactly as
  written in people_mentioned. Use concrete, culturally specific details that fit the family's
  background and home. If the upload has a date, any year you mention must match it. Do not
  invent other people's names.
- If an upload has "sparse": "short", the notes are one short line (under 15 words).
  "no_date": never mention a year or date. "no_people": name nobody.
- photo_prompt: one sentence describing the photo for an image generator: era, setting,
  activity, number of people, photo style. Never include any person's name. End with "no text".
- voice_script: only if voice_speaker is set (otherwise null). 40-80 words spoken by that
  person about the photo, casual, with natural fillers ("um", "uh", "like") and pauses ("...").
  It must agree with the notes.
- Two uploads of the same memory are two relatives describing the same event in their own
  words; keep any date or place they are given, even if they differ.
- Never mention illness, diagnoses, memory problems or anything medical about the focal
  person. Keep the tone warm and ordinary."""

# Added only when the plan gives uploaders personas (v3+), so v2 prompts stay unchanged.
PERSONA_INSTRUCTIONS = """

Each uploader has a persona in "personas": style instructions for how that person writes
(length, tone, what they notice, how they give dates, register). Write each upload in its
uploader's style, and a voice_script in its speaker's style. A persona's word range replaces
the 40-110 words above. Personas change style only: the dates, places and people in the plan,
and the "sparse" rules, always win."""
PERSONA_VERSION = "persona-v1"


def _spec_payload(spec: FamilySpec) -> dict:
    """The spec as JSON, without the style fields when they are empty (keeps v2 cache keys)."""
    data = spec.model_dump(mode="json")
    for key in ("writer", "personas"):
        if not data.get(key):
            data.pop(key, None)
    return data


def instructions_for(spec: FamilySpec) -> str:
    """The system instructions; the persona block only when the family has personas."""
    return INSTRUCTIONS + (PERSONA_INSTRUCTIONS if spec.personas else "")


def prompt_version(spec: FamilySpec) -> str:
    """The prompt version recorded with each response and used in the cache key."""
    return f"{PROMPT_VERSION}+{PERSONA_VERSION}" if spec.personas else PROMPT_VERSION


def cache_key(spec: FamilySpec, feedback: list[str], model: str) -> str:
    """sha256 over everything that changes the response."""
    payload = json.dumps(
        {
            "spec": _spec_payload(spec),
            "feedback": feedback,
            "prompt": prompt_version(spec),
            "model": model,
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def prompt_input(spec: FamilySpec, feedback: list[str]) -> str:
    """The user message: the spec without fields the model does not need, plus feedback.

    Personas are sent as their style sentences, not as trait codes.
    """
    public = _spec_payload(spec)
    public.pop("family_id")
    public.pop("writer", None)
    for person in public["people"]:
        person.pop("voice", None)
        person.pop("nickname", None)
    if spec.personas:
        public["personas"] = {name: describe(p) for name, p in spec.personas.items()}
    text = json.dumps(public, indent=1)
    if feedback:
        text += "\n\nA previous attempt failed these checks; fix them:\n- " + "\n- ".join(feedback)
    return text


def write_family(
    spec: FamilySpec,
    feedback: list[str],
    settings: GeneratorSettings,
    cache_dir: Path,
    client=None,
    provider: str = "openai",
) -> tuple[WrittenFamily, dict]:
    """Return the written family and usage ({'input', 'output', 'cached', 'provider', 'model'}).

    A cached response returns the usage recorded when it was paid for, flagged cached=True,
    so the report can show what the dataset cost even when a re-run pays nothing.
    """
    model = settings.writer_model(provider)
    path = cache_dir / f"{cache_key(spec, feedback, model)}.json"
    if path.is_file():
        cached = json.loads(path.read_text())
        return WrittenFamily.model_validate(cached["written"]), {
            "input": cached["usage"]["input"],
            "output": cached["usage"]["output"],
            "cached": True,
            "provider": cached.get("provider", provider),
            "model": cached["model"],
        }
    mod = writers.module(provider)
    reply = mod.call(
        client or mod.client(settings), model, instructions_for(spec), prompt_input(spec, feedback)
    )
    usage = {"input": reply.input_tokens, "output": reply.output_tokens, "cached": False}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "written": reply.written.model_dump(mode="json"),
                "provider": provider,
                "model": reply.model,
                "response_id": reply.response_id,
                "usage": usage,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    return reply.written, {**usage, "provider": provider, "model": reply.model}
