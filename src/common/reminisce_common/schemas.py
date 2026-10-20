"""Pydantic models shared by the collector, processor and API.

Two groups:
- What families supply (FamilyNotes) — stored verbatim, the only source of verified facts.
- What models return (Transcript, SceneDescription, ExtractedEvent) — always unverified
  until the processor's provenance step checks a value against the family's own words.
"""

from typing import Literal

from pydantic import BaseModel, Field

FactSource = Literal["family_upload", "transcript", "vlm", "llm_inferred"]
ClaimedSource = Literal["family_notes", "transcript", "scene", "inferred"]
DatePrecision = Literal["day", "month", "year", "decade", "unknown"]
LifePeriod = Literal["childhood", "young_adult", "midlife", "recent", "unknown"]


# ---- Family input ---------------------------------------------------------------


class FamilyNotes(BaseModel):
    """Everything an uploader typed about one upload, exactly as supplied."""

    uploader_name: str
    uploader_relationship: str | None = None
    notes: str
    caption: str | None = None
    approx_date: str | None = None  # 'YYYY', 'YYYY-MM', 'YYYY-MM-DD' or 'YYYYs'
    place: str | None = None
    people_mentioned: list[str] = Field(default_factory=list)
    emotional_weight: int | None = Field(default=None, ge=1, le=5)
    external_ref: str | None = None  # synthetic memory key / real manifest item id


# ---- Model outputs (all unverified) ---------------------------------------------


class Word(BaseModel):
    """One transcribed word with its start/end time in seconds."""

    word: str
    start: float
    end: float


class Transcript(BaseModel):
    """Speech-to-text result. `raw` keeps the full provider response."""

    text: str
    words: list[Word]
    avg_logprob: float | None = None
    max_no_speech_prob: float | None = None
    raw: dict


class SceneDescription(BaseModel):
    """What a vision model may say about a photo: scene fields only.

    There is deliberately no field for names, relationships or exact dates — the model
    must not guess who is in a family photo or when it was taken.
    """

    setting: str
    activities: list[str]
    objects: list[str]
    num_people: int
    approx_era: str
    mood: str


class SourcedValue(BaseModel):
    """A value plus the source the LLM claims it came from (checked later in code)."""

    value: str
    claimed_source: ClaimedSource


class ExtractedEvent(BaseModel):
    """LLM merge of notes + transcript + scene into one structured memory event."""

    title: str
    summary: str
    approx_date: SourcedValue | None
    place: SourcedValue | None
    people: list[SourcedValue]
    details: list[SourcedValue]
    emotional_weight: int | None


# ---- Stored records --------------------------------------------------------------


class Fact(BaseModel):
    """One provenance-tagged detail about an event (a row in `facts`)."""

    field: str
    value: str
    source: FactSource
    verified: bool
    source_person_id: str | None = None


# ---- API contracts ---------------------------------------------------------------


class RetrieveRequest(BaseModel):
    """Body of POST /retrieve."""

    family_id: str
    query: str = Field(min_length=1, max_length=500)
    k: int = Field(default=5, ge=1, le=20)


class RetrievedMemory(BaseModel):
    """One retrieval hit: the event, its similarity score and the exact chunk text."""

    event_id: str
    title: str
    score: float
    chunk_text: str


class RetrieveResponse(BaseModel):
    """Response of POST /retrieve."""

    family_id: str
    query: str
    embedding_model: str
    results: list[RetrievedMemory]
