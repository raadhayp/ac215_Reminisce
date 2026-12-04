"""Possible duplicate memories that a family member can confirm or reject.

GET  /families/{id}/duplicate-candidates                     pairs logged by the processor
POST /families/{id}/duplicate-candidates/{cid}/decision      record same / different / unsure

The processor logs pairs it did not link automatically but that look close (similar text with
a shared person, or the same photo with dates too far apart). Recording a decision changes
nothing in the memory graph yet: decisions are labeled data for recalibrating linking (M4).
A pair decided "different" is never logged again.
"""

from datetime import datetime
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from deps import get_conn, parse_uuid, refuse_in_public_demo, require_family
from reminisce_common import db

router = APIRouter(tags=["duplicates"])

Status = Literal["pending", "same", "different", "unsure"]


class Decision(BaseModel):
    decision: Literal["same", "different", "unsure"]
    decided_by: str = Field(min_length=1, max_length=100)


class Candidate(BaseModel):
    id: str
    event_a: str
    event_b: str
    title_a: str
    title_b: str
    similarity: float
    signals: dict
    status: Status
    decided_by: str | None
    decided_at: datetime | None


SELECT = """
SELECT c.id::text, c.event_a::text, c.event_b::text, ea.title AS title_a, eb.title AS title_b,
       c.similarity, c.signals, c.status, c.decided_by, c.decided_at
FROM duplicate_candidates c
JOIN memory_events ea ON ea.id = c.event_a AND ea.family_id = c.family_id
JOIN memory_events eb ON eb.id = c.event_b AND eb.family_id = c.family_id
WHERE c.family_id = %(family_id)s
"""


@router.get("/families/{family_id}/duplicate-candidates", response_model=list[Candidate])
def list_candidates(
    status: Status | None = None,
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """This family's candidate pairs, most similar first; optionally only one status."""
    return db.fetch_all(
        conn,
        SELECT + " AND (%(status)s::text IS NULL OR c.status = %(status)s) "
        "ORDER BY c.similarity DESC",
        family_id=family_id,
        status=status,
    )


@router.post(
    "/families/{family_id}/duplicate-candidates/{candidate_id}/decision",
    response_model=Candidate,
    dependencies=[Depends(refuse_in_public_demo)],
)
def decide(
    candidate_id: str,
    body: Decision,
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Record a family member's decision on one pair (404 if it is not this family's)."""
    cid = parse_uuid(candidate_id, "candidate")
    row = db.execute(
        conn,
        """UPDATE duplicate_candidates
           SET status = %(decision)s, decided_by = %(by)s, decided_at = now(), updated_at = now()
           WHERE family_id = %(family_id)s AND id = %(id)s
           RETURNING id""",
        family_id=family_id,
        id=cid,
        decision=body.decision,
        by=body.decided_by,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="candidate not found")
    return db.fetch_one(conn, SELECT + " AND c.id = %(id)s", family_id=family_id, id=cid)
