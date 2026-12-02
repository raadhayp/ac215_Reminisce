"""Data passed between the generator's steps. Every step reads and writes these as JSON files.

    plan   -> <out>/specs.json         FamilySpec per family (public: no ground truth)
           -> <out>/labels.json        Labels: which items are hard cases (never in family.json)
           -> <truth-out>/truth_specs.json   TruthSpec per family (profile, forgetting rule)
    write  -> <out>/families/<id>/family.json, <out>/write_log.json
    media  -> <out>/families/<id>/media/*
    truth  -> <truth-out>/<id>.json
    validate -> <out>/report.json, <out>/report.md

Code decides every structured field (who, when, where, file names, voices). A writer (the
LLM or the template writer) only writes prose, in the narrow `Written*` schema below.
"""

from typing import Literal

from pydantic import BaseModel, Field

Sparse = Literal["short", "no_date", "no_people"]


class PersonSpec(BaseModel):
    name: str
    relationship: str
    birth_year: int
    gender: Literal["female", "male"]
    is_focal: bool = False
    nickname: str | None = None  # an everyday short form, used only for alias hard cases
    aliases: list[str] = Field(default_factory=list)  # family-supplied aliases (family.json)
    voice: str | None = None


class UploadSpec(BaseModel):
    uploader: str
    approx_date: str | None
    place: str | None
    people_mentioned: list[str]
    emotional_weight: int = Field(ge=1, le=5)
    voice_speaker: str | None = None  # set when this upload has a voice note
    sparse: Sparse | None = None


class MemorySpec(BaseModel):
    memory_key: str
    life_period: str
    theme: str
    uploads: list[UploadSpec] = Field(min_length=1)


class FamilySpec(BaseModel):
    family_id: str
    family_name: str
    culture: str
    home: str
    home_is_us: bool
    birth_decade: str
    structure: str
    focal_person: str
    people: list[PersonSpec]
    memories: list[MemorySpec]
    # Style only (not facts): which writer provider writes this family, and each uploader's
    # persona traits. Empty for configs without writer_mix / personas (v2 and earlier).
    writer: str | None = None
    personas: dict[str, dict[str, str]] = Field(default_factory=dict)


class TruthSpec(BaseModel):
    """The hidden part of a plan. Written only under the ground-truth folder."""

    family_id: str
    profile: str
    forgetting_rule: str


class SameEventLabel(BaseModel):
    family_id: str
    memory_key: str
    conflict_field: Literal["year", "place"] | None = None


class AliasLabel(BaseModel):
    family_id: str
    memory_key: str
    person: str
    alias: str


class NearMissLabel(BaseModel):
    family_id: str
    memory_keys: tuple[str, str]


class SparseLabel(BaseModel):
    family_id: str
    memory_key: str
    upload: int
    kind: Sparse


class Labels(BaseModel):
    """Hard cases, labeled for validation and for the merge-threshold calibration."""

    dataset: str
    same_event_pairs: list[SameEventLabel] = Field(default_factory=list)
    aliases: list[AliasLabel] = Field(default_factory=list)
    near_miss_pairs: list[NearMissLabel] = Field(default_factory=list)
    sparse_items: list[SparseLabel] = Field(default_factory=list)

    def for_family(self, family_id: str) -> "Labels":
        """Only this family's labels."""
        return Labels(
            dataset=self.dataset,
            same_event_pairs=[x for x in self.same_event_pairs if x.family_id == family_id],
            aliases=[x for x in self.aliases if x.family_id == family_id],
            near_miss_pairs=[x for x in self.near_miss_pairs if x.family_id == family_id],
            sparse_items=[x for x in self.sparse_items if x.family_id == family_id],
        )


class Plan(BaseModel):
    """Everything `plan` writes to the public side (specs.json)."""

    dataset: str
    seed: int
    config_hash: str
    families: list[FamilySpec]


class TruthPlan(BaseModel):
    """Everything `plan` writes to the ground-truth side (truth_specs.json)."""

    dataset: str
    families: list[TruthSpec]


# What a writer returns: prose only.


class WrittenUpload(BaseModel):
    caption: str
    notes: str
    photo_prompt: str
    voice_script: str | None


class WrittenMemory(BaseModel):
    memory_key: str
    uploads: list[WrittenUpload]


class WrittenFamily(BaseModel):
    memories: list[WrittenMemory]


class FamilyLog(BaseModel):
    """What happened to one family during `write`."""

    family_id: str
    attempts: int
    status: Literal["ok", "dropped"]
    problems: list[list[str]] = Field(default_factory=list)  # one list per failed attempt
    input_tokens: int = 0  # calls paid for in this run
    output_tokens: int = 0
    cached_input_tokens: int = 0  # responses replayed from the cache (paid for earlier)
    cached_output_tokens: int = 0
    planned_writer: str | None = None  # the provider the plan assigned
    writer: str | None = None  # the provider that wrote the saved text (after any fallback)
    model: str | None = None
    fallback: str | None = None  # why the fallback writer was used, if it was
    cost_usd: float = 0.0  # paid in this run, at the provider's prices


class WriteLog(BaseModel):
    """write_log.json: per-family attempts, drops and token usage."""

    dataset: str
    writer: Literal["template", "llm"]
    model: str | None
    prompt_version: str
    families: list[FamilyLog]
