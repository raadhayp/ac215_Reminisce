"""Build and store the retrieval chunk for a memory event.

Shared by the data-processor (after each upload) and the api-service (after a family
member confirms, rejects or undoes a fact, merges a person, or marks a media flag "wrong"),
so both render exactly the same text.

One memory event = one chunk. A memory is already the natural unit someone asks about
("the wedding", "the bakery opening"); splitting by token windows would cut one memory
across chunks and mix the end of one memory with the start of another.

The chunk text uses a fixed template so the same event always produces the same text:

    Title, Verified facts, Summary (model-written, unverified), Place, Life period, People,
    then every scene description labelled "Scene (unverified):". A place or person on the
    Place and People lines that no verified fact gives is marked "(unverified)" (event-v3).

Re-chunking happens whenever an event changes (a new upload is linked to it, or one of the
review actions above changes its facts). The life
period comes from reminisce_common.dates.life_period, which the synthetic generator shares.
"""

import logging
from dataclasses import dataclass, field

import psycopg
from pgvector import Vector

from reminisce_common import db
from reminisce_common.config import get_settings
from reminisce_common.embeddings import embed
from reminisce_common.logging import log_step
from reminisce_common.schemas import SceneDescription

# Stored with every chunk; bump it whenever the template below changes.
CHUNK_STRATEGY_VERSION = "event-v3"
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
    aliases: dict[str, list[str]] = field(default_factory=dict)  # canonical name -> aliases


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
    given = {(f.field, f.value) for f in chunk.facts if f.verified}

    def label(field: str, value: str) -> str:
        # The event's place and people can come from a model guess; say so unless family gave it.
        names = [value, *chunk.aliases.get(value, [])] if field == "person" else [value]
        return value if any((field, n) in given for n in names) else f"{value} (unverified)"

    people = [label("person", p) for p in sorted(set(chunk.people))]
    lines += [
        f"Summary (model-written, unverified): {chunk.summary}",
        f"Place: {label('place', chunk.place) if chunk.place else 'unknown'}",
        f"Life period: {chunk.life_period.replace('_', ' ')}",
        f"People: {', '.join(people) or 'unknown'}",
    ]
    lines += [f"Scene (unverified): {s}" for s in sorted(set(chunk.scenes))]
    return "\n".join(lines)


def scene_text(scene: SceneDescription) -> str:
    """One line used in the chunk text (deterministic field order)."""
    parts = [
        f"setting: {scene.setting}",
        f"activities: {', '.join(scene.activities)}" if scene.activities else "",
        f"objects: {', '.join(scene.objects)}" if scene.objects else "",
        f"people visible: {scene.num_people}",
        f"era: {scene.approx_era}",
        f"mood: {scene.mood}",
    ]
    return "; ".join(p for p in parts if p)


def rebuild_chunk(
    conn: psycopg.Connection,
    family_id: str,
    event_id: str,
    run_id: str | None,
    logger: logging.Logger,
    item_id: str,
) -> str:
    """Rebuild and re-embed the chunk of one event from what is stored now.

    Facts whose latest family review is a rejection are left out, and so is a rejected place
    or person on the event's Place and People lines (unless a family member gave that same
    value), so retrieval and chat never cite a detail the family said is wrong. Details from a
    voice note the family said is not about this photo (retired 'wrong_photo') count as
    rejected; a confirmation that was undone (retired 'undone') is simply left out.
    """
    settings = get_settings()
    event = db.fetch_one(
        conn,
        "SELECT * FROM memory_events WHERE family_id = %(family_id)s AND id = %(id)s",
        family_id=family_id,
        id=event_id,
    )
    all_facts = db.fetch_all(
        conn,
        """SELECT field, value, verified, conflict_group,
                  f.retired_reason IS NOT NULL OR coalesce(
                      (SELECT r.decision FROM fact_reviews r
                       WHERE r.family_id = f.family_id AND r.fact_id = f.id
                       ORDER BY r.created_at DESC, r.id DESC LIMIT 1) = 'reject', false)
                  AS rejected
           FROM facts f WHERE f.family_id = %(family_id)s AND f.event_id = %(id)s
             AND f.retired_reason IS DISTINCT FROM 'undone'""",
        family_id=family_id,
        id=event_id,
    )
    facts = [f for f in all_facts if not f["rejected"]]
    verified = {(f["field"], f["value"]) for f in facts if f["verified"]}
    # A place or person the family rejected, and no family member gave, is dropped from the
    # event's Place and People lines too (the processor fills those from model guesses).
    rejected = {
        (f["field"], f["value"])
        for f in all_facts
        if f["rejected"] and (f["field"], f["value"]) not in verified
    }
    people = db.fetch_all(
        conn,
        """SELECT p.canonical_name, p.aliases
           FROM event_people ep JOIN people p ON p.id = ep.person_id
           WHERE p.family_id = %(family_id)s AND ep.event_id = %(id)s""",
        family_id=family_id,
        id=event_id,
    )
    scenes = db.fetch_all(
        conn,
        """SELECT s.* FROM scene_descriptions s
           JOIN event_media em ON em.media_item_id = s.media_item_id
           JOIN media_items m ON m.id = s.media_item_id
           WHERE m.family_id = %(family_id)s AND em.event_id = %(id)s""",
        family_id=family_id,
        id=event_id,
    )
    text = build_chunk_text(
        ChunkInput(
            title=event["title"],
            summary=event["summary"],
            place=None if ("place", event["place"]) in rejected else event["place"],
            life_period=event["life_period"],
            people=[
                p["canonical_name"]
                for p in people
                if ("person", p["canonical_name"]) not in rejected
            ],
            facts=[
                ChunkFact(f["field"], f["value"], f["verified"], f["conflict_group"] is not None)
                for f in facts
            ],
            scenes=[scene_text(SceneDescription.model_validate(s)) for s in scenes],
            # A verified fact may name a person by an old or merged name (see merge_person).
            aliases={p["canonical_name"]: p["aliases"] for p in people},
        )
    )
    with log_step(logger, "embed", item_id=item_id, model=settings.embedding_model):
        [vector] = embed([text])
    db.execute(
        conn,
        """INSERT INTO memory_chunks (event_id, family_id, chunk_text, embedding, embedding_model,
                                      chunk_strategy_version, pipeline_run_id, updated_at)
           VALUES (%(id)s, %(family_id)s, %(text)s, %(vec)s, %(model)s, %(version)s, %(run)s, now())
           ON CONFLICT (event_id) DO UPDATE SET
               chunk_text = EXCLUDED.chunk_text, embedding = EXCLUDED.embedding,
               embedding_model = EXCLUDED.embedding_model,
               chunk_strategy_version = EXCLUDED.chunk_strategy_version,
               pipeline_run_id = EXCLUDED.pipeline_run_id, updated_at = now()""",
        id=event_id,
        family_id=family_id,
        text=text,
        vec=Vector(vector),
        model=settings.embedding_model,
        version=CHUNK_STRATEGY_VERSION,
        run=run_id,
    )
    return text
