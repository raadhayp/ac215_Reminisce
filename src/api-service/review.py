"""Family review of model-made facts and of people the pipeline could not identify.

GET  /families/{id}/review                          everything waiting for a family member
POST /families/{id}/facts/{fact_id}/review          confirm / reject / unsure one model fact
POST /families/{id}/facts/{fact_id}/review/undo     undo your own latest decision on it
POST /families/{id}/people/{person_id}/confirm      "yes, we know who this is"
POST /families/{id}/people/{person_id}/merge        "this is the same person as ..."

Confirming never flips the model fact's `verified` flag. It inserts a NEW family_upload fact
with the reviewer as source_person_id, so only family input is ever verified and the model's
original claim keeps its provenance. Every decision is logged in fact_reviews. After a
decision the event's retrieval chunk is rebuilt in the same transaction: a confirmed value
moves into "Verified facts", and a fact whose latest review is 'reject' is left out, so
search and chat cannot cite it.

Undo appends an 'undo' review (the history keeps every decision). Undoing a confirmation
retires the verified copy it made (retired_at, never deleted), so the model fact is unverified
and back in the queue; undoing a rejection makes the latest review 'undo', so the fact is back
in the chunk and the queue shows it without the "not right" mark.

Duplicate-candidate pairs are listed here too, but decided through duplicates.py.
"""

import logging
import uuid
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from deps import get_conn, parse_uuid, refuse_in_public_demo, require_family
from reminisce_common import db
from reminisce_common.chunks import rebuild_chunk
from reminisce_common.dates import year_of

router = APIRouter(tags=["review"])
logger = logging.getLogger("api-service")

CONFLICT_FIELDS = ("date", "place")  # the same fields the processor checks for conflicts
RECENT_LIMIT = 20  # confirmed facts listed for undo in the review queue


class FactReview(BaseModel):
    decision: Literal["confirm", "reject", "unsure"]
    reviewer_person_id: str


class Undo(BaseModel):
    reviewer_person_id: str


class Merge(BaseModel):
    into_person_id: str


def _same(field: str, a: str, b: str) -> bool:
    """True if two values say the same thing (dates by year, places if one contains the other).

    shortcut: a simpler version of the processor's extract.same_fact (no shared module yet);
    move both into reminisce_common if they ever need to agree exactly.
    """
    if field == "date":
        return year_of(a) is not None and year_of(a) == year_of(b)
    a, b = " ".join(a.lower().split()), " ".join(b.lower().split())
    if field == "place":
        return a in b or b in a
    return a == b


@router.get("/families/{family_id}/review")
def review_queue(
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Everything a family member can review: model facts, duplicate pairs, conflicts, people.

    Model facts whose value the family has already given (verified on the same event) are
    left out, so a confirmed fact leaves the queue; rejected and unsure ones stay, with
    their latest review, so the UI can show them as such. Confirmed ones are listed under
    recently_confirmed (newest first) so the reviewer can still undo them.
    """
    facts = db.fetch_all(
        conn,
        """SELECT f.id::text, f.event_id::text, e.title AS event_title, f.field, f.value,
                  f.source, f.media_item_id::text, f.created_at, r.latest_review
           FROM facts f
           JOIN memory_events e ON e.id = f.event_id AND e.family_id = f.family_id
           LEFT JOIN LATERAL (
               SELECT json_build_object('decision', r.decision,
                                        'reviewer_person_id', r.reviewer_person_id,
                                        'created_at', r.created_at) AS latest_review
               FROM fact_reviews r WHERE r.family_id = f.family_id AND r.fact_id = f.id
               ORDER BY r.created_at DESC, r.id DESC LIMIT 1) r ON true
           WHERE f.family_id = %(family_id)s AND NOT f.verified AND f.retired_at IS NULL
           ORDER BY e.title, f.field, f.value""",
        family_id=family_id,
    )
    verified = db.fetch_all(
        conn,
        """SELECT f.id::text, f.event_id::text, e.title AS event_title, f.field, f.value,
                  f.conflict_group::text, f.source_person_id::text,
                  p.canonical_name AS source_person_name
           FROM facts f
           JOIN memory_events e ON e.id = f.event_id AND e.family_id = f.family_id
           LEFT JOIN people p ON p.id = f.source_person_id AND p.family_id = f.family_id
           WHERE f.family_id = %(family_id)s AND f.verified AND f.retired_at IS NULL
           ORDER BY f.created_at, f.id""",
        family_id=family_id,
    )
    unverified = [
        f
        for f in facts
        if not any(
            v["event_id"] == f["event_id"] and _same(f["field"], f["value"], v["value"])
            for v in verified
            if v["field"] == f["field"]
        )
    ]
    queued = {f["id"] for f in unverified}
    recently_confirmed = sorted(
        (
            f
            for f in facts
            if f["id"] not in queued
            and f["latest_review"]
            and f["latest_review"]["decision"] == "confirm"
        ),
        key=lambda f: f["latest_review"]["created_at"],
        reverse=True,
    )[:RECENT_LIMIT]
    conflicts: dict[str, dict] = {}
    for v in verified:
        if v["conflict_group"]:
            group = conflicts.setdefault(
                v["conflict_group"],
                {
                    "conflict_group": v["conflict_group"],
                    "event_id": v["event_id"],
                    "event_title": v["event_title"],
                    "field": v["field"],
                    "facts": [],
                },
            )
            group["facts"].append(
                {k: v[k] for k in ("id", "value", "source_person_id", "source_person_name")}
            )
    pairs = db.fetch_all(
        conn,
        """SELECT c.id::text, c.similarity, c.signals,
                  c.event_a::text, ea.title AS title_a, ea.approx_date AS date_a,
                  ea.place AS place_a,
                  c.event_b::text, eb.title AS title_b, eb.approx_date AS date_b,
                  eb.place AS place_b
           FROM duplicate_candidates c
           JOIN memory_events ea ON ea.id = c.event_a AND ea.family_id = c.family_id
           JOIN memory_events eb ON eb.id = c.event_b AND eb.family_id = c.family_id
           WHERE c.family_id = %(family_id)s AND c.status = 'pending'
           ORDER BY c.similarity DESC""",
        family_id=family_id,
    )
    people = db.fetch_all(
        conn,
        """SELECT id::text, canonical_name, aliases FROM people
           WHERE family_id = %(family_id)s AND needs_confirmation ORDER BY canonical_name""",
        family_id=family_id,
    )
    return {
        "unverified_facts": unverified,
        "duplicate_candidates": pairs,
        "conflicts": list(conflicts.values()),
        "people_to_confirm": people,
        "recently_confirmed": recently_confirmed,
    }


def _confirm(conn: psycopg.Connection, family_id: str, fact: dict, reviewer: str) -> str:
    """Return the id of a verified family_upload fact saying the same thing (new if needed).

    If an equal verified fact already exists on the event, it is reused (no second copy).
    If the reviewer's value disagrees with an existing verified date or place, both go into
    one conflict group, exactly as when two relatives upload different years.
    """
    existing = db.fetch_all(
        conn,
        """SELECT id::text, value, conflict_group::text FROM facts
           WHERE family_id = %(family_id)s AND event_id = %(event)s AND field = %(field)s
             AND verified AND retired_at IS NULL ORDER BY created_at, id""",
        family_id=family_id,
        event=fact["event_id"],
        field=fact["field"],
    )
    for row in existing:
        if _same(fact["field"], fact["value"], row["value"]):
            return row["id"]
    new = db.execute(
        conn,
        """INSERT INTO facts (family_id, event_id, media_item_id, field, value, source,
                              source_person_id, verified)
           VALUES (%(family_id)s, %(event)s, %(media)s, %(field)s, %(value)s, 'family_upload',
                   %(person)s, true)
           RETURNING id::text""",
        family_id=family_id,
        event=fact["event_id"],
        media=fact["media_item_id"],
        field=fact["field"],
        value=fact["value"],
        person=reviewer,
    )
    if fact["field"] in CONFLICT_FIELDS and existing:
        group = next((r["conflict_group"] for r in existing if r["conflict_group"]), None)
        db.execute(
            conn,
            """UPDATE facts SET conflict_group = %(group)s
               WHERE family_id = %(family_id)s AND id = ANY(%(ids)s::uuid[])""",
            family_id=family_id,
            group=group or str(uuid.uuid4()),
            ids=[new["id"], *(r["id"] for r in existing)],
        )
    return new["id"]


def _model_fact(conn: psycopg.Connection, family_id: str, fact_id: str) -> dict:
    """This family's unverified, unretired fact, locked until commit (404 otherwise).

    The lock makes two decisions on one fact (two undos, say) run one after the other.
    """
    fact = db.fetch_one(
        conn,
        """SELECT id::text, event_id::text, media_item_id::text, field, value FROM facts
           WHERE family_id = %(family_id)s AND id = %(id)s AND NOT verified
             AND retired_at IS NULL
           FOR UPDATE""",
        family_id=family_id,
        id=parse_uuid(fact_id, "fact"),
    )
    if fact is None:
        raise HTTPException(status_code=404, detail="fact not found")
    return fact


def _latest_review(conn: psycopg.Connection, family_id: str, fact_id: str) -> dict | None:
    """The newest decision recorded on a fact (None if there is none yet)."""
    return db.fetch_one(
        conn,
        """SELECT id::text, decision, reviewer_person_id::text, confirmed_fact_id::text
           FROM fact_reviews WHERE family_id = %(family_id)s AND fact_id = %(fact)s
           ORDER BY created_at DESC, id DESC LIMIT 1""",
        family_id=family_id,
        fact=fact_id,
    )


def _reviewer(conn: psycopg.Connection, family_id: str, person_id: str) -> str:
    """The reviewer's id if they are one of this family's people and not the focal person."""
    try:
        reviewer_id = str(uuid.UUID(person_id))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="reviewer is not one of this family") from exc
    reviewer = db.fetch_one(
        conn,
        "SELECT is_focal FROM people WHERE family_id = %(family_id)s AND id = %(id)s",
        family_id=family_id,
        id=reviewer_id,
    )
    if reviewer is None:
        raise HTTPException(status_code=400, detail="reviewer is not one of this family")
    if reviewer["is_focal"]:
        raise HTTPException(
            status_code=400, detail="the person the memories are about cannot be the reviewer"
        )
    return reviewer_id


@router.post(
    "/families/{family_id}/facts/{fact_id}/review",
    status_code=201,
    dependencies=[Depends(refuse_in_public_demo)],
)
def review_fact(
    fact_id: str,
    body: FactReview,
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Record one family member's decision on a model fact and rebuild the event's chunk.

    The reviewer must be one of this family's people and not the focal person (400).
    Only unverified (model) facts can be reviewed; 404 for any other id. Confirming a fact
    whose latest decision is already a confirmation is refused (409), so one undo always
    takes the confirmation back (a double click would otherwise leave nothing to retire).
    """
    fact = _model_fact(conn, family_id, fact_id)
    reviewer_id = _reviewer(conn, family_id, body.reviewer_person_id)
    latest = _latest_review(conn, family_id, fact["id"])
    if body.decision == "confirm" and latest and latest["decision"] == "confirm":
        raise HTTPException(status_code=409, detail="this detail is already confirmed")
    confirmed = _confirm(conn, family_id, fact, reviewer_id) if body.decision == "confirm" else None
    review = db.execute(
        conn,
        """INSERT INTO fact_reviews (family_id, fact_id, decision, reviewer_person_id,
                                     confirmed_fact_id)
           VALUES (%(family_id)s, %(fact)s, %(decision)s, %(reviewer)s, %(confirmed)s)
           RETURNING id::text, created_at""",
        family_id=family_id,
        fact=fact["id"],
        decision=body.decision,
        reviewer=reviewer_id,
        confirmed=confirmed,
    )
    rebuild_chunk(conn, family_id, fact["event_id"], None, logger, fact["id"])
    return {
        "review_id": review["id"],
        "fact_id": fact["id"],
        "event_id": fact["event_id"],
        "decision": body.decision,
        "reviewer_person_id": reviewer_id,
        "confirmed_fact_id": confirmed,
        "created_at": review["created_at"],
    }


def _retire_copy(conn: psycopg.Connection, family_id: str, review: dict) -> str | None:
    """Retire the verified copy a confirmation made; return its id (None if it made none).

    A copy made by this confirmation has the review's created_at, because both rows were
    inserted in one transaction and now() is the transaction's start. A verified fact the
    family had already given (which the confirmation only pointed at) is never retired.
    A conflict group the copy was in is cleared if the facts left in it now agree.
    """
    copy = db.execute(
        conn,
        """UPDATE facts c SET retired_at = now(), retired_reason = 'undone'
           FROM fact_reviews r
           WHERE c.family_id = %(family_id)s AND c.id = %(copy)s AND c.retired_at IS NULL
             AND r.family_id = c.family_id AND r.id = %(review)s AND r.created_at = c.created_at
           RETURNING c.id::text, c.field, c.conflict_group::text""",
        family_id=family_id,
        copy=review["confirmed_fact_id"],
        review=review["id"],
    )
    if copy is None:
        return None
    settle_conflicts(conn, family_id, [copy])
    return copy["id"]


def settle_conflicts(conn: psycopg.Connection, family_id: str, retired: list[dict]) -> None:
    """After facts were retired, clear each of their conflict groups whose active facts agree.

    `retired` rows carry `field` and `conflict_group`. A group left with one fact, or with
    facts that say the same thing, is no longer a disagreement.
    """
    for row in retired:
        if not row["conflict_group"]:
            continue
        rest = db.fetch_all(
            conn,
            """SELECT value FROM facts WHERE family_id = %(family_id)s
                 AND conflict_group = %(group)s AND retired_at IS NULL""",
            family_id=family_id,
            group=row["conflict_group"],
        )
        if all(_same(row["field"], rest[0]["value"], r["value"]) for r in rest):
            db.execute(
                conn,
                """UPDATE facts SET conflict_group = NULL
                   WHERE family_id = %(family_id)s AND conflict_group = %(group)s
                     AND retired_at IS NULL""",
                family_id=family_id,
                group=row["conflict_group"],
            )


@router.post(
    "/families/{family_id}/facts/{fact_id}/review/undo",
    dependencies=[Depends(refuse_in_public_demo)],
)
def undo_review(
    fact_id: str,
    body: Undo,
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Undo the latest decision on a model fact, if the same family member made it.

    409 if there is nothing to undo (no decision, or the latest is already an undo, so undoing
    twice is refused) or if someone else made the latest decision. Rebuilds the chunk.
    """
    fact = _model_fact(conn, family_id, fact_id)
    reviewer_id = _reviewer(conn, family_id, body.reviewer_person_id)
    latest = _latest_review(conn, family_id, fact["id"])
    if latest is None or latest["decision"] == "undo":
        raise HTTPException(status_code=409, detail="there is no decision to undo")
    if latest["reviewer_person_id"] != reviewer_id:
        raise HTTPException(
            status_code=409, detail="only the family member who decided can undo it"
        )
    retired = (
        _retire_copy(conn, family_id, latest)
        if latest["decision"] == "confirm" and latest["confirmed_fact_id"]
        else None
    )
    review = db.execute(
        conn,
        """INSERT INTO fact_reviews (family_id, fact_id, decision, reviewer_person_id)
           VALUES (%(family_id)s, %(fact)s, 'undo', %(reviewer)s)
           RETURNING id::text, created_at""",
        family_id=family_id,
        fact=fact["id"],
        reviewer=reviewer_id,
    )
    rebuild_chunk(conn, family_id, fact["event_id"], None, logger, fact["id"])
    return {
        "review_id": review["id"],
        "fact_id": fact["id"],
        "event_id": fact["event_id"],
        "undone_decision": latest["decision"],
        "retired_fact_id": retired,
        "created_at": review["created_at"],
    }


@router.post(
    "/families/{family_id}/people/{person_id}/confirm",
    dependencies=[Depends(refuse_in_public_demo)],
)
def confirm_person(
    person_id: str,
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Mark a person the pipeline created from a name mention as known to the family."""
    row = db.execute(
        conn,
        """UPDATE people SET needs_confirmation = false
           WHERE family_id = %(family_id)s AND id = %(id)s
           RETURNING id::text, canonical_name, aliases, needs_confirmation""",
        family_id=family_id,
        id=parse_uuid(person_id, "person"),
    )
    if row is None:
        raise HTTPException(status_code=404, detail="person not found")
    return row


# Rows that point at a person, moved to the kept person on a merge (event_people is separate:
# it has a primary key on (event, person), so it is copied with ON CONFLICT DO NOTHING).
PERSON_REFERENCES = (
    """UPDATE facts SET source_person_id = %(target)s
       WHERE family_id = %(family_id)s AND source_person_id = %(source)s""",
    """UPDATE fact_reviews SET reviewer_person_id = %(target)s
       WHERE family_id = %(family_id)s AND reviewer_person_id = %(source)s""",
    """UPDATE media_items SET uploader_person_id = %(target)s
       WHERE family_id = %(family_id)s AND uploader_person_id = %(source)s""",
)


@router.post(
    "/families/{family_id}/people/{person_id}/merge",
    dependencies=[Depends(refuse_in_public_demo)],
)
def merge_person(
    person_id: str,
    body: Merge,
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """A family member says a person the pipeline could not identify is someone already known.

    Within this family only: the unidentified person's memories, facts (as their source),
    reviews and uploads move to the kept person, whose aliases gain the other's names (so later
    mentions resolve to them), and the unidentified record is removed. Only people with
    needs_confirmation can be merged away (409 otherwise); the kept person must be another of
    this family's people (400). No fact's `verified` flag changes. Affected chunks are rebuilt.
    """
    source = db.fetch_one(
        conn,
        """SELECT id::text, canonical_name, aliases, needs_confirmation FROM people
           WHERE family_id = %(family_id)s AND id = %(id)s FOR UPDATE""",
        family_id=family_id,
        id=parse_uuid(person_id, "person"),
    )
    if source is None:
        raise HTTPException(status_code=404, detail="person not found")
    if not source["needs_confirmation"]:
        raise HTTPException(status_code=409, detail="only an unidentified person can be merged")
    try:
        into_id = str(uuid.UUID(body.into_person_id))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="person is not one of this family") from exc
    target = db.fetch_one(
        conn,
        """SELECT id::text, canonical_name, aliases FROM people
           WHERE family_id = %(family_id)s AND id = %(id)s FOR UPDATE""",
        family_id=family_id,
        id=into_id,
    )
    if target is None or target["id"] == source["id"]:
        raise HTTPException(status_code=400, detail="person is not one of this family")
    ids = {"source": source["id"], "target": target["id"]}
    events = db.fetch_all(
        conn,
        """SELECT ep.event_id::text, ep.role FROM event_people ep
           JOIN memory_events e ON e.id = ep.event_id AND e.family_id = %(family_id)s
           WHERE ep.person_id = %(source)s""",
        family_id=family_id,
        **ids,
    )
    for e in events:
        db.execute(
            conn,
            """INSERT INTO event_people (event_id, person_id, role)
               SELECT id, %(target)s, %(role)s FROM memory_events
               WHERE family_id = %(family_id)s AND id = %(event)s
               ON CONFLICT DO NOTHING""",
            family_id=family_id,
            target=target["id"],
            role=e["role"],
            event=e["event_id"],
        )
    for sql in PERSON_REFERENCES:
        db.execute(conn, sql, family_id=family_id, **ids)
    names = [source["canonical_name"], *source["aliases"]]
    aliases = list(target["aliases"])
    aliases += [n for n in names if n != target["canonical_name"] and n not in aliases]
    # Deleting the unidentified person also deletes its event_people rows (ON DELETE CASCADE).
    db.execute(
        conn,
        "DELETE FROM people WHERE family_id = %(family_id)s AND id = %(source)s",
        family_id=family_id,
        **ids,
    )
    merged = db.execute(
        conn,
        """UPDATE people SET aliases = %(aliases)s WHERE family_id = %(family_id)s
             AND id = %(target)s
           RETURNING id::text, canonical_name, aliases, needs_confirmation""",
        family_id=family_id,
        aliases=aliases,
        **ids,
    )
    for e in events:
        rebuild_chunk(conn, family_id, e["event_id"], None, logger, source["id"])
    return merged
