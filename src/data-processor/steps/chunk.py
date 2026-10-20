"""Build the retrieval chunk for a memory event.

One memory event = one chunk. A memory is already the natural unit someone asks about
("the wedding", "the bakery opening"); splitting by token windows would cut one memory
across chunks and mix the end of one memory with the start of another.

The chunk text uses a fixed template so the same event always produces the same text:

    Title, Verified facts, Summary (model-written, unverified), Place, Life period, People,
    then every scene description labelled "Scene (unverified):"

Re-chunking happens whenever an event changes (a new upload is linked to it).
"""

import re
from dataclasses import dataclass, field
from datetime import date

from steps.extract import year_of

# Stored with every chunk; bump it whenever the template below changes.
CHUNK_STRATEGY_VERSION = "event-v2"
FIELD_ORDER = {"date": 0, "place": 1, "person": 2, "detail": 3}


@dataclass
class ChunkFact:
    field: str
    value: str
    verified: bool
    in_conflict: bool = False


@dataclass
class ChunkInput:
    """Everything the template needs, already loaded from the database."""

    title: str
    summary: str
    place: str | None
    life_period: str
    people: list[str]
    facts: list[ChunkFact]
    scenes: list[str] = field(default_factory=list)


def date_precision(approx_date: str | None) -> str:
    """'day' | 'month' | 'year' | 'decade' | 'unknown' from the date string's shape."""
    if not approx_date:
        return "unknown"
    value = approx_date.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return "day"
    if re.fullmatch(r"\d{4}-\d{2}", value):
        return "month"
    if re.fullmatch(r"\d{4}s", value):
        return "decade"
    if re.fullmatch(r"\d{4}", value):
        return "year"
    return "unknown"


def life_period(
    approx_date: str | None, focal_birth_year: int | None, today: date | None = None
) -> str:
    """Which part of the focal person's life an event falls in.

    By age at the event: <18 childhood, <35 young adult, otherwise midlife — except that
    midlife events from the last 10 years are "recent". (Checking age first matters for
    young focal people: for a 20-year-old, everything is within the last 10 years.)
    """
    year = year_of(approx_date)
    if year is None or focal_birth_year is None:
        return "unknown"
    today = today or date.today()
    age = year - focal_birth_year
    if age < 18:
        return "childhood"
    if age < 35:
        return "young_adult"
    return "recent" if year >= today.year - 10 else "midlife"


def build_chunk_text(chunk: ChunkInput) -> str:
    """Render the deterministic chunk text (pure; sorted so input order never matters)."""
    verified = sorted(
        {
            (FIELD_ORDER.get(f.field, 9), f.field, f.value, f.in_conflict)
            for f in chunk.facts
            if f.verified
        }
    )
    lines = [f"Title: {chunk.title}", "Verified facts:"]
    if verified:
        for _, fname, value, conflict in verified:
            note = " (family members disagree)" if conflict else ""
            lines.append(f"- {fname}: {value}{note}")
    else:
        lines.append("- none yet")
    lines += [
        f"Summary (model-written, unverified): {chunk.summary}",
        f"Place: {chunk.place or 'unknown'}",
        f"Life period: {chunk.life_period.replace('_', ' ')}",
        f"People: {', '.join(sorted(set(chunk.people))) or 'unknown'}",
    ]
    lines += [f"Scene (unverified): {s}" for s in sorted(set(chunk.scenes))]
    return "\n".join(lines)
