"""Step 2, write: specs -> family.json, with validation and repair.

For each family: a writer (template or LLM) returns prose, code assembles family.json from
the spec plus that prose, and the family-level checks run straight away (media does not exist
yet, so file checks wait for `validate`). A failing family is rewritten with the problems
fed back, up to `max_retries` times, then dropped and logged. Nothing is paid for media of a
family that will be dropped.

In real mode each family goes to its planned writer provider. A provider that fails twice
(an API error after the SDK's own retries, or text that fails the checks) hands the family to
the fallback writer (OpenAI); a provider without credentials does so from the start. Both
are recorded in write_log.json. One family's failure never stops the run.
"""

import json
import shutil
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from generator import llm_writer, template_writer, writers
from generator.checks import Embedder, check_family
from generator.config import GeneratorConfig
from generator.cost import estimate_write, guard, text_cost
from generator.specs import (
    FamilyLog,
    FamilySpec,
    Labels,
    Plan,
    WriteLog,
    WrittenFamily,
)

FAILURES_BEFORE_FALLBACK = 2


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


def fallback_for(providers: set[str] | None) -> str:
    """The fallback writer: OpenAI, or the first provider that has credentials."""
    if providers is None or writers.FALLBACK in providers:
        return writers.FALLBACK
    return sorted(providers)[0]


def write_family(
    spec: FamilySpec,
    labels: Labels,
    config: GeneratorConfig,
    families_dir: Path,
    embed: Embedder,
    *,
    mock: bool,
    llm,
    providers: set[str] | None = None,
    audio_ext: str | None = None,
) -> FamilyLog:
    """Write one family with up to `max_retries` repairs; saves family.json if it passes.

    `llm(spec, feedback, provider) -> (WrittenFamily, usage)` is the real writer; `providers`
    are the ones with credentials (None = all).
    """
    family_dir = families_dir / spec.family_id
    family_labels = labels.for_family(spec.family_id)
    audio_ext = audio_ext or ("wav" if mock else "mp3")
    log = FamilyLog(family_id=spec.family_id, attempts=0, status="dropped")
    fallback = fallback_for(providers)
    provider = "template"
    if not mock:
        log.planned_writer = provider = spec.writer or writers.FALLBACK
        if providers is not None and provider not in providers:
            log.fallback = f"no credentials for {provider}"
            provider = fallback
    failures = 0
    feedback: list[str] = []
    for attempt in range(config.max_retries + 1):
        log.attempts = attempt + 1
        if mock:
            written = template_writer.write_family(spec, config.seed, attempt)
        else:
            if provider != fallback and failures >= FAILURES_BEFORE_FALLBACK:
                log.fallback = f"{provider} failed {failures} times"
                provider, failures = fallback, 0
            try:
                written, usage = llm(spec, feedback, provider)
            except Exception as exc:  # noqa: BLE001 — one family's API error must not stop the run
                failures += 1
                log.problems.append([f"[api] {provider}: {type(exc).__name__}: {str(exc)[:200]}"])
                continue
            log.model = usage.get("model")
            if usage.get("cached"):
                log.cached_input_tokens += usage["input"]
                log.cached_output_tokens += usage["output"]
            else:
                log.input_tokens += usage["input"]
                log.output_tokens += usage["output"]
                log.cost_usd += text_cost(
                    config.prices.writer(provider), usage["input"], usage["output"]
                )
        try:
            data = assemble(spec, written, audio_ext)
        except ValueError as exc:
            failures += 1
            feedback = [str(exc)]
            log.problems.append(feedback)
            continue
        results = check_family(
            data, family_dir, spec, family_labels, config, embed, check_files=False
        )
        feedback = [f"[{check}] {p}" for check, problems in results.items() for p in problems]
        if not feedback:
            log.writer = provider
            # Which writer produced the text; style metadata, ignored by the collector.
            data["generator"] = {"writer": provider, "model": log.model}
            family_dir.mkdir(parents=True, exist_ok=True)
            (family_dir / "family.json").write_text(json.dumps(data, indent=2) + "\n")
            log.status = "ok"
            break
        failures += 1
        log.problems.append(feedback)
    log.cost_usd = round(log.cost_usd, 6)
    if log.status == "dropped":
        shutil.rmtree(family_dir, ignore_errors=True)
        print(f"dropped {spec.family_id} after {log.attempts} attempts")
    return log


def write_estimate(
    plan: Plan, config: GeneratorConfig, providers: set[str] | None = None
) -> dict[str, float]:
    """USD estimate per provider (families whose provider has no credentials go to the fallback)."""
    fallback = fallback_for(providers)
    by_provider: dict[str, list[FamilySpec]] = {}
    for spec in plan.families:
        provider = spec.writer or writers.FALLBACK
        if providers is not None and provider not in providers:
            provider = fallback
        by_provider.setdefault(provider, []).append(spec)
    return {
        provider: round(
            estimate_write(
                config.prices,
                len(specs),
                sum(len(m.uploads) for f in specs for m in f.memories),
                provider,
                personas=bool(config.personas),
            ),
            4,
        )
        for provider, specs in sorted(by_provider.items())
    }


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
    providers: set[str] | None = None,
) -> WriteLog:
    """Write every family (with retries) and write_log.json; returns the log.

    `llm(spec, feedback, provider) -> (WrittenFamily, usage)` is the real writer; mock mode
    uses the template writer. Passing it in keeps this function testable without an API.
    Families are independent, so real-mode calls run `workers` at a time; mock mode is
    instant and stays sequential. The log keeps the plan's family order either way.
    """
    if not mock:
        estimate = write_estimate(plan, config, providers)
        print(
            "writer estimate by provider: "
            + ", ".join(f"{k} ${v:.2f}" for k, v in estimate.items())
        )
        guard("writing", sum(estimate.values()), config.max_cost_usd, yes)
    families_dir = out / "families"
    audio_ext = "wav" if mock or config.media == "placeholder" else "mp3"

    def one(spec: FamilySpec) -> FamilyLog:
        return write_family(
            spec,
            labels,
            config,
            families_dir,
            embed,
            mock=mock,
            llm=llm,
            providers=providers,
            audio_ext=audio_ext,
        )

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
    if not mock and model is None:
        used = Counter(f"{f.writer}:{f.model}" for f in logs if f.status == "ok")
        model = ", ".join(sorted(used)) or None
    write_log = WriteLog(
        dataset=plan.dataset,
        writer="template" if mock else "llm",
        model=None if mock else model,
        prompt_version=(
            "template-v1"
            if mock
            else llm_writer.PROMPT_VERSION
            + (f"+{llm_writer.PERSONA_VERSION}" if config.personas else "")
        ),
        families=logs,
    )
    (out / "write_log.json").write_text(write_log.model_dump_json(indent=2) + "\n")
    return write_log
