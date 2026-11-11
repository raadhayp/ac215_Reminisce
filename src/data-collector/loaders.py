"""Read synthetic and real family data from disk into `CollectedFamily` objects."""

import json
import logging
from pathlib import Path

import yaml

from reminisce_common.family_data import (
    CollectedFamily,
    CollectedPerson,
    CollectedUpload,
    RealManifest,
    SyntheticFamily,
)
from reminisce_common.logging import log
from reminisce_common.schemas import FamilyNotes


def load_synthetic(synthetic_dir: Path) -> list[CollectedFamily]:
    """Load the seed set: every data/synthetic/families/<id>/family.json."""
    return _load_family_files(
        sorted((synthetic_dir / "families").glob("*/family.json")), "synthetic"
    )


def load_generated(generated_dir: Path, logger: logging.Logger) -> list[CollectedFamily]:
    """Load every generated dataset: <generated_dir>/<dataset>/families/<id>/family.json.

    A missing or empty folder is skipped with a log line (the datasets come from DVC, so a
    fresh clone without bucket access has none).
    """
    files = sorted(generated_dir.glob("*/families/*/family.json")) if generated_dir.exists() else []
    if not files:
        log(
            logger,
            f"no generated data found under {generated_dir}; skipping",
            step="load_generated",
        )
    return _load_family_files(files, "generated")


def _load_family_files(family_files: list[Path], source: str) -> list[CollectedFamily]:
    """Turn family.json files (seed or generated, same schema) into CollectedFamily objects."""
    families = []
    for family_file in family_files:
        raw = SyntheticFamily.model_validate(json.loads(family_file.read_text()))
        base = family_file.parent
        relationships = {p.name: p.relationship for p in raw.people}
        uploads = []
        for memory in raw.memories:
            for up in memory.uploads:
                notes = FamilyNotes(
                    uploader_name=up.uploader,
                    uploader_relationship=relationships.get(up.uploader),
                    notes=up.notes,
                    caption=up.caption,
                    approx_date=up.approx_date,
                    place=up.place,
                    people_mentioned=up.people_mentioned,
                    emotional_weight=up.emotional_weight,
                    external_ref=memory.memory_key,
                )
                audio = base / up.voice_note.file if up.voice_note else None
                uploads.append(
                    CollectedUpload(photo_path=base / up.photo.file, audio_path=audio, notes=notes)
                )
        people = [
            CollectedPerson(
                name=p.name,
                relationship=p.relationship,
                birth_year=p.birth_year,
                is_focal=p.is_focal,
                aliases=p.aliases,
            )
            for p in raw.people
        ]
        families.append(
            CollectedFamily(
                family_id=raw.family_id,
                name=raw.family_name,
                source=source,
                allow_external_models=True,  # fake data: safe to send to model APIs
                people=people,
                uploads=uploads,
            )
        )
    return families


def load_real(real_dir: Path, logger: logging.Logger) -> list[CollectedFamily]:
    """Load every data/raw/real/<id>/manifest.yaml; items without consent are dropped.

    An empty or missing folder is normal (the grader has no real data) and is skipped
    with a log line.
    """
    manifests = sorted(real_dir.glob("*/manifest.yaml")) if real_dir.exists() else []
    if not manifests:
        log(logger, f"no real data found under {real_dir}; skipping", step="load_real")
        return []
    families = []
    for manifest_file in manifests:
        raw = RealManifest.model_validate(yaml.safe_load(manifest_file.read_text()))
        base = manifest_file.parent
        people = [
            CollectedPerson(
                name=raw.focal_person.name,
                relationship="self",
                birth_year=raw.focal_person.birth_year,
                is_focal=True,
            )
        ]
        people += [
            CollectedPerson(name=p.name, relationship=p.relationship, birth_year=p.birth_year)
            for p in raw.people
        ]
        known = {p.name for p in people}
        uploads, rejected = [], 0
        for i, item in enumerate(raw.items):
            if item.consent is not True:
                rejected += 1
                log(
                    logger,
                    f"rejected item {i} ({item.media_file}): consent is not true",
                    logging.WARNING,
                    step="consent",
                    family_id=raw.family_id,
                )
                continue
            if item.uploader_name not in known:  # the uploader is a family member too
                people.append(
                    CollectedPerson(
                        name=item.uploader_name,
                        relationship=item.uploader_relationship,
                        birth_year=None,
                    )
                )
                known.add(item.uploader_name)
            notes = FamilyNotes(
                uploader_name=item.uploader_name,
                uploader_relationship=item.uploader_relationship,
                notes=item.notes,
                caption=item.caption,
                approx_date=item.approx_date,
                place=item.place,
                people_mentioned=item.people_mentioned,
                emotional_weight=item.emotional_weight,
                external_ref=f"{raw.family_id}:{i}",
            )
            audio = base / item.voice_note_file if item.voice_note_file else None
            uploads.append(
                CollectedUpload(photo_path=base / item.media_file, audio_path=audio, notes=notes)
            )
        families.append(
            CollectedFamily(
                family_id=raw.family_id,
                name=raw.family_name or raw.family_id,
                source="real",
                allow_external_models=raw.allow_external_models,
                people=people,
                uploads=uploads,
                rejected_no_consent=rejected,
            )
        )
    return families
