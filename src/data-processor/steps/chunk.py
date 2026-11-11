"""Build the retrieval chunk for a memory event.

One memory event = one chunk. A memory is already the natural unit someone asks about
("the wedding", "the bakery opening"); splitting by token windows would cut one memory
across chunks and mix the end of one memory with the start of another.

The chunk text uses a fixed template so the same event always produces the same text:

    Title, Verified facts, Summary (model-written, unverified), Place, Life period, People,
    then every scene description labelled "Scene (unverified):"

Re-chunking happens whenever an event changes (a new upload is linked to it). The life
period comes from reminisce_common.dates.life_period, which the synthetic generator shares.
"""

from dataclasses import dataclass, field

from reminisce_common.dates import date_precision  # noqa: F401 (used as chunk.date_precision)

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
