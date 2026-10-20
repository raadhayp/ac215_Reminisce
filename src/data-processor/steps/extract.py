"""Step 3: event extraction, then provenance assignment in code.

The LLM merges notes + transcript + scene into an ExtractedEvent where every value carries
a *claimed* source. We do not trust that claim. `assign_provenance` decides each fact's
source from evidence:

- verified `family_upload` only if the value is supported by what the family typed
  (structured fields or the notes text, compared after normalization);
- otherwise `transcript` if the transcript supports it and the LLM said so, `vlm` if the
  scene description supports it and the LLM said so, and `llm_inferred` for everything else.

So a value the LLM claims came from the family notes, but which is not in them, is
downgraded to unverified. The family's structured fields (date, place) always become
verified facts directly, without going through the LLM at all.
"""

import re

import models
from reminisce_common.schemas import (
    ExtractedEvent,
    Fact,
    FamilyNotes,
    SceneDescription,
    SourcedValue,
    Transcript,
)

STOPWORDS = {
    "a",
    "an",
    "the",
    "and",
    "or",
    "of",
    "to",
    "in",
    "on",
    "at",
    "for",
    "with",
    "was",
    "were",
    "is",
    "her",
    "his",
    "their",
    "she",
    "he",
    "they",
    "it",
    "that",
    "this",
    "as",
    "by",
    "from",
    "had",
    "has",
    "be",
    "been",
    "so",
    "then",
    "up",
    "out",
    "all",
}


def run(
    notes: FamilyNotes,
    transcript: Transcript | None,
    scene: SceneDescription | None,
    scope: models.Scope,
    allow_external: bool = False,
) -> ExtractedEvent:
    """Call the extraction model (or its mock)."""
    return models.extract_event(notes, transcript, scene, scope, allow_external)


def normalize(text: str) -> str:
    """Lowercase, drop punctuation, collapse whitespace."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def content_tokens(text: str) -> set[str]:
    """Normalized words minus stopwords."""
    return {t for t in normalize(text).split() if t not in STOPWORDS}


def supported_by(value: str, text: str) -> bool:
    """True if `value` is stated in `text`.

    Either the normalized value appears verbatim, or every content word of the value
    appears in the text (tolerates reordering and small function words, not new facts).
    """
    value_n, text_n = normalize(value), normalize(text)
    if not value_n or not text_n:
        return False
    if f" {value_n} " in f" {text_n} ":
        return True
    tokens = content_tokens(value)
    return bool(tokens) and tokens <= set(text_n.split())


def year_of(approx_date: str | None) -> int | None:
    """Leading 4-digit year of a date string, if any."""
    match = re.match(r"\s*(\d{4})", approx_date or "")
    return int(match.group(1)) if match else None


def family_text(notes: FamilyNotes) -> str:
    """Everything the family typed, as one string for support checks."""
    parts = [
        notes.notes,
        notes.caption or "",
        notes.place or "",
        notes.approx_date or "",
        " ".join(notes.people_mentioned),
    ]
    return " ".join(parts)


def family_facts(notes: FamilyNotes) -> list[Fact]:
    """Verified facts straight from the uploader's structured fields."""
    facts = []
    if notes.approx_date:
        facts.append(
            Fact(field="date", value=notes.approx_date, source="family_upload", verified=True)
        )
    if notes.place:
        facts.append(Fact(field="place", value=notes.place, source="family_upload", verified=True))
    for name in notes.people_mentioned:
        facts.append(Fact(field="person", value=name, source="family_upload", verified=True))
    return facts


def _family_supports(field: str, value: str, notes: FamilyNotes) -> bool:
    """Field-aware check against the family's own input."""
    if field == "date":
        family_year = year_of(notes.approx_date)
        if family_year is not None and year_of(value) == family_year:
            return True
        return supported_by(value, notes.notes)
    if (
        field == "place"
        and notes.place
        and (supported_by(value, notes.place) or supported_by(notes.place, value))
    ):
        return True
    if field == "person" and normalize(value) in {normalize(p) for p in notes.people_mentioned}:
        return True
    return supported_by(value, family_text(notes))


def classify(
    field: str,
    sourced: SourcedValue,
    notes: FamilyNotes,
    transcript: Transcript | None,
    scene: SceneDescription | None,
) -> Fact:
    """Assign the real source of one extracted value (pure)."""
    value = sourced.value.strip()
    if _family_supports(field, value, notes):
        return Fact(field=field, value=value, source="family_upload", verified=True)
    if (
        sourced.claimed_source == "transcript"
        and transcript
        and supported_by(value, transcript.text)
    ):
        return Fact(field=field, value=value, source="transcript", verified=False)
    if (
        sourced.claimed_source == "scene"
        and scene
        and supported_by(
            value, " ".join([scene.setting, *scene.activities, *scene.objects, scene.mood])
        )
    ):
        return Fact(field=field, value=value, source="vlm", verified=False)
    return Fact(field=field, value=value, source="llm_inferred", verified=False)


def same_fact(fact: Fact, field: str, value: str) -> bool:
    """True if `fact` says the same thing as (field, value).

    Dates compare by year (one may be less precise); places match if one contains the
    other; everything else compares normalized text.
    """
    if fact.field != field:
        return False
    if field == "date":
        return year_of(fact.value) == year_of(value)
    if field == "place":
        return supported_by(fact.value, value) or supported_by(value, fact.value)
    return normalize(fact.value) == normalize(value)


def assign_provenance(
    extracted: ExtractedEvent,
    notes: FamilyNotes,
    transcript: Transcript | None,
    scene: SceneDescription | None,
) -> list[Fact]:
    """All facts for one upload: structured family facts first, then classified LLM values.

    An LLM value that repeats something already recorded is dropped, so each fact appears
    once, with the strongest provenance.
    """
    facts = family_facts(notes)
    candidates: list[tuple[str, SourcedValue]] = []
    if extracted.approx_date:
        candidates.append(("date", extracted.approx_date))
    if extracted.place:
        candidates.append(("place", extracted.place))
    candidates += [("person", p) for p in extracted.people]
    candidates += [("detail", d) for d in extracted.details]
    for field, sourced in candidates:
        if not sourced.value.strip():
            continue
        fact = classify(field, sourced, notes, transcript, scene)
        if not any(same_fact(fact, e.field, e.value) for e in facts):
            facts.append(fact)
    return facts
