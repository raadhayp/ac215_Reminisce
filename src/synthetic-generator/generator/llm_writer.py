"""The LLM writer (MOCK_MODELS=false): one Structured Outputs call per family.

The model receives the family's spec (people, memories, dates, places, who uploads what)
and returns prose only, in the narrow WrittenFamily schema. Code already fixed every
structured field, so the model cannot change who was there or when.

Every response is cached under <cache-dir>/<sha256(spec + feedback + prompt version + model)>.json,
so re-running the same config costs nothing and gives the same text.
"""

import hashlib
import json
from pathlib import Path

from generator.settings import GeneratorSettings, openai_client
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


def cache_key(spec: FamilySpec, feedback: list[str], model: str) -> str:
    """sha256 over everything that changes the response."""
    payload = json.dumps(
        {
            "spec": spec.model_dump(mode="json"),
            "feedback": feedback,
            "prompt": PROMPT_VERSION,
            "model": model,
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def prompt_input(spec: FamilySpec, feedback: list[str]) -> str:
    """The user message: the spec without fields the model does not need, plus feedback."""
    public = spec.model_dump(
        mode="json", exclude={"people": {"__all__": {"voice", "nickname"}}, "family_id": True}
    )
    text = json.dumps(public, indent=1)
    if feedback:
        text += "\n\nA previous attempt failed these checks; fix them:\n- " + "\n- ".join(feedback)
    return text


def write_family(
    spec: FamilySpec, feedback: list[str], settings: GeneratorSettings, cache_dir: Path, client=None
) -> tuple[WrittenFamily, dict]:
    """Return the written family and token usage ({'input': n, 'output': n, 'cached': bool}).

    A cached response returns the usage recorded when it was paid for, flagged cached=True,
    so the report can show what the dataset cost even when a re-run pays nothing.
    """
    model = settings.writer_model()
    path = cache_dir / f"{cache_key(spec, feedback, model)}.json"
    if path.is_file():
        cached = json.loads(path.read_text())
        return WrittenFamily.model_validate(cached["written"]), {
            "input": cached["usage"]["input"],
            "output": cached["usage"]["output"],
            "cached": True,
        }
    client = client or openai_client(settings)
    response = client.responses.parse(
        model=model,
        reasoning={"effort": "low"},
        instructions=INSTRUCTIONS,
        input=[{"role": "user", "content": prompt_input(spec, feedback)}],
        text_format=WrittenFamily,
    )
    written = response.output_parsed
    usage = {
        "input": response.usage.input_tokens,
        "output": response.usage.output_tokens,
        "cached": False,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "written": written.model_dump(mode="json"),
                "model": response.model,
                "response_id": response.id,
                "usage": usage,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    return written, usage
