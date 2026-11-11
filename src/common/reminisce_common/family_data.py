"""Family data formats, as pydantic models.

- Synthetic families: data/synthetic/families/<family_id>/family.json (the seed set, in git)
  and data/synthetic/generated/<dataset>/families/<family_id>/family.json (generated, DVC).
- Real families: data/raw/real/<family_id>/manifest.yaml (DVC-tracked, never in git).

Both are converted into the same `CollectedFamily` so validation and registration have
one code path. These models live in reminisce_common because the collector and the
synthetic-generator read and write the same formats and run the same validator.
"""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from reminisce_common.schemas import FamilyNotes


class SyntheticPerson(BaseModel):
    name: str
    relationship: str
    birth_year: int
    is_focal: bool = False
    aliases: list[str] = Field(default_factory=list)
    voice: str | None = None  # TTS voice, used only by the media generator


class SyntheticPhoto(BaseModel):
    file: str
    prompt: str


class SyntheticVoiceNote(BaseModel):
    file: str
    speaker: str
    script: str


class SyntheticUpload(BaseModel):
    uploader: str
    caption: str
    approx_date: str | None = None  # generated sparse items may have no date
    place: str | None = None
    people_mentioned: list[str]
    emotional_weight: int = Field(ge=1, le=5)
    notes: str
    photo: SyntheticPhoto
    voice_note: SyntheticVoiceNote | None = None


class SyntheticMemory(BaseModel):
    memory_key: str
    uploads: list[SyntheticUpload] = Field(min_length=1)


class SyntheticFamily(BaseModel):
    family_id: str
    family_name: str
    home_region: str
    focal_person: str
    people: list[SyntheticPerson]
    memories: list[SyntheticMemory]


class RealFocal(BaseModel):
    name: str
    birth_year: int


class RealPerson(BaseModel):
    name: str
    relationship: str
    birth_year: int | None = None


class RealItem(BaseModel):
    media_file: str
    uploader_name: str
    uploader_relationship: str
    notes: str
    caption: str | None = None
    approx_date: str | None = None
    place: str | None = None
    people_mentioned: list[str] = Field(default_factory=list)
    voice_note_file: str | None = None
    emotional_weight: int | None = Field(default=None, ge=1, le=5)
    consent: bool = False
    sha256: str | None = None  # of the stored photo; written by the intake CLI


class RealManifest(BaseModel):
    family_id: str
    family_name: str | None = None
    # Separate consent to send this family's photos/notes to external model APIs.
    allow_external_models: bool = False
    focal_person: RealFocal
    people: list[RealPerson] = Field(default_factory=list)
    items: list[RealItem]


class CollectedPerson(BaseModel):
    name: str
    relationship: str | None
    birth_year: int | None
    is_focal: bool = False
    aliases: list[str] = Field(default_factory=list)


class CollectedUpload(BaseModel):
    photo_path: Path
    audio_path: Path | None
    notes: FamilyNotes


class CollectedFamily(BaseModel):
    family_id: str
    name: str
    source: Literal["synthetic", "generated", "real"]
    allow_external_models: bool
    people: list[CollectedPerson]
    uploads: list[CollectedUpload]
    rejected_no_consent: int = 0


def collect_synthetic(
    raw: SyntheticFamily, base: Path, source: Literal["synthetic", "generated"]
) -> CollectedFamily:
    """Normalize one family.json (seed or generated) into a CollectedFamily.

    `base` is the family's folder; media paths in family.json are relative to it.
    Synthetic data is fake, so it may be sent to model APIs (allow_external_models=True).
    """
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
    return CollectedFamily(
        family_id=raw.family_id,
        name=raw.family_name,
        source=source,
        allow_external_models=True,
        people=people,
        uploads=uploads,
    )
