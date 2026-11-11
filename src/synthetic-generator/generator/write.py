"""Step 2, write: specs -> family.json, with validation and repair.

For each family: a writer (template or LLM) returns prose, code assembles family.json from
the spec plus that prose, and the family-level checks run straight away (media does not exist
yet, so file checks wait for `validate`). A failing family is rewritten with the problems
fed back, up to `max_retries` times, then dropped and logged. Nothing is paid for media of a
family that will be dropped.
"""

import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from generator import llm_writer, template_writer
from generator.checks import Embedder, check_family
from generator.config import GeneratorConfig
from generator.cost import estimate_write, guard
from generator.specs import (
    FamilyLog,
    FamilySpec,
    Labels,
    Plan,
    WriteLog,
    WrittenFamily,
)


def media_name(memory_key: str, index: int, n_uploads: int, kind: str, audio_ext: str) -> str:
    """'media/m03_photo.jpg', or 'media/m03b_voice.wav' for the second upload of a memory."""
    suffix = "abcdefgh"[index] if n_uploads > 1 else ""
    ext = "jpg" if kind == "photo" else audio_ext
    return f"media/{memory_key}{suffix}_{kind}.{ext}"


def assemble(spec: FamilySpec, written: WrittenFamily, audio_ext: str) -> dict:
    """family.json from the spec (structure) and the writer's prose.

    Raises ValueError if the writer returned a different set of memories or uploads.
    """
    by_key = {m.memory_key: m for m in written.memories}
    memories = []
    for memory in spec.memories:
        prose = by_key.get(memory.memory_key)
        if prose is None or len(prose.uploads) != len(memory.uploads):
            raise ValueError(f"writer returned the wrong uploads for {memory.memory_key}")
        uploads = []
        for i, (up, text) in enumerate(zip(memory.uploads, prose.uploads, strict=True)):
            n = len(memory.uploads)
            entry = {
                "uploader": up.uploader,
                "caption": text.caption,
                "approx_date": up.approx_date,
                "place": up.place,
                "people_mentioned": up.people_mentioned,
                "emotional_weight": up.emotional_weight,
                "notes": text.notes,
                "photo": {
                    "file": media_name(memory.memory_key, i, n, "photo", audio_ext),
                    "prompt": text.photo_prompt,
                },
            }
            if up.voice_speaker:
                if not text.voice_script:
                    raise ValueError(f"writer returned no voice script for {memory.memory_key}")
                entry["voice_note"] = {
                    "file": media_name(memory.memory_key, i, n, "voice", audio_ext),
                    "speaker": up.voice_speaker,
                    "script": text.voice_script,
                }
            uploads.append(entry)
        memories.append({"memory_key": memory.memory_key, "uploads": uploads})
    return {
        "family_id": spec.family_id,
        "family_name": spec.family_name,
        "home_region": spec.home,
        "focal_person": spec.focal_person,
        "people": [
            {
                "name": p.name,
                "relationship": p.relationship,
                "birth_year": p.birth_year,
                "is_focal": p.is_focal,
                "aliases": p.aliases,
                "voice": p.voice,
            }
            for p in spec.people
        ],
        "memories": memories,
    }


def write_family(
    spec: FamilySpec,
    labels: Labels,
    config: GeneratorConfig,
    families_dir: Path,
    embed: Embedder,
    *,
    mock: bool,
    llm,
) -> FamilyLog:
    """Write one family with up to `max_retries` repairs; saves family.json if it passes."""
    family_dir = families_dir / spec.family_id
    family_labels = labels.for_family(spec.family_id)
    audio_ext = "wav" if mock else "mp3"
    log = FamilyLog(family_id=spec.family_id, attempts=0, status="dropped")
    feedback: list[str] = []
    for attempt in range(config.max_retries + 1):
        log.attempts = attempt + 1
        if mock:
            written = template_writer.write_family(spec, config.seed, attempt)
        else:
            written, usage = llm(spec, feedback)
            if usage.get("cached"):
                log.cached_input_tokens += usage["input"]
                log.cached_output_tokens += usage["output"]
            else:
                log.input_tokens += usage["input"]
                log.output_tokens += usage["output"]
        try:
            data = assemble(spec, written, audio_ext)
        except ValueError as exc:
            feedback = [str(exc)]
            log.problems.append(feedback)
            continue
        results = check_family(
            data, family_dir, spec, family_labels, config, embed, check_files=False
        )
        feedback = [f"[{check}] {p}" for check, problems in results.items() for p in problems]
        if not feedback:
            family_dir.mkdir(parents=True, exist_ok=True)
            (family_dir / "family.json").write_text(json.dumps(data, indent=2) + "\n")
            log.status = "ok"
            break
        log.problems.append(feedback)
    if log.status == "dropped":
        shutil.rmtree(family_dir, ignore_errors=True)
        print(f"dropped {spec.family_id} after {log.attempts} attempts")
    return log


def write_dataset(
    plan: Plan,
    labels: Labels,
    config: GeneratorConfig,
    out: Path,
    embed: Embedder,
    *,
    mock: bool,
    llm=None,
    model: str | None = None,
    yes: bool = False,
    workers: int = 8,
) -> WriteLog:
    """Write every family (with retries) and write_log.json; returns the log.

    `llm(spec, feedback) -> (WrittenFamily, usage)` is the real writer; mock mode uses the
    template writer. Passing it in keeps this function testable without an API.
    Families are independent, so real-mode calls run `workers` at a time; mock mode is
    instant and stays sequential. The log keeps the plan's family order either way.
    """
    if not mock:
        n_uploads = sum(len(m.uploads) for f in plan.families for m in f.memories)
        guard(
            "writing",
            estimate_write(config.prices, len(plan.families), n_uploads),
            config.max_cost_usd,
            yes,
        )
    families_dir = out / "families"

    def one(spec: FamilySpec) -> FamilyLog:
        return write_family(spec, labels, config, families_dir, embed, mock=mock, llm=llm)

    if mock or workers <= 1:
        logs = [one(spec) for spec in plan.families]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            logs = list(pool.map(one, plan.families))  # map keeps the plan's order

    # Families from an earlier run of this folder that are not in the plan any more.
    planned = {f.family_id for f in plan.families}
    for stale in sorted(families_dir.glob("*")) if families_dir.exists() else []:
        if stale.name not in planned:
            shutil.rmtree(stale)
    write_log = WriteLog(
        dataset=plan.dataset,
        writer="template" if mock else "llm",
        model=None if mock else model,
        prompt_version=llm_writer.PROMPT_VERSION if not mock else "template-v1",
        families=logs,
    )
    (out / "write_log.json").write_text(write_log.model_dump_json(indent=2) + "\n")
    return write_log
