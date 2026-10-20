"""Input formats the collector accepts, as pydantic models.

- Synthetic families: data/synthetic/families/<family_id>/family.json (committed to git).
- Real families: data/raw/real/<family_id>/manifest.yaml (DVC-tracked, never in git).

Both are converted into the same `CollectedFamily` so validation and registration have
one code path.
"""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from reminisce_common.schemas import FamilyNotes

# ---- synthetic family.json ------------------------------------------------------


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
    approx_date: str
    place: str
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


# ---- real manifest.yaml ----------------------------------------------------------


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


class RealManifest(BaseModel):
    family_id: str
    family_name: str | None = None
    # Separate consent to send this family's photos/notes to external model APIs.
    allow_external_models: bool = False
    focal_person: RealFocal
    people: list[RealPerson] = Field(default_factory=list)
    items: list[RealItem]


# ---- normalized form used by validation + registration ------------------------------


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
    source: Literal["synthetic", "real"]
    allow_external_models: bool
    people: list[CollectedPerson]
    uploads: list[CollectedUpload]
    rejected_no_consent: int = 0
