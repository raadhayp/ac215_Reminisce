"""Photos whose voice note may belong to another photo, for a family member to check.

GET  /families/{id}/media-flags                  flags logged by the processor's media check
POST /families/{id}/media-flags/{fid}/decision   mark one "ok" (it matches) or "wrong"

The processor compares each photo's scene description with its voice note and notes; below
MEDIA_MISMATCH_THRESHOLD it logs a flag. A flag changes nothing in the memory graph: it only
asks the family to look, like a duplicate candidate.
"""

from datetime import datetime
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from deps import get_conn, parse_uuid, refuse_in_public_demo, require_family
from reminisce_common import db

router = APIRouter(tags=["media-flags"])

Status = Literal["pending", "ok", "wrong"]


class Decision(BaseModel):
    decision: Literal["ok", "wrong"]


class MediaFlag(BaseModel):
    id: str
    media_item_id: str
    event_id: str | None
    event_title: str | None
    kind: str
    score: float
    status: Status
    created_at: datetime
    decided_at: datetime | None


SELECT = """
SELECT f.id::text, f.media_item_id::text, e.id::text AS event_id, e.title AS event_title,
       f.kind, f.score, f.status, f.created_at, f.decided_at
FROM media_flags f
LEFT JOIN event_media em ON em.media_item_id = f.media_item_id
LEFT JOIN memory_events e ON e.id = em.event_id AND e.family_id = f.family_id
WHERE f.family_id = %(family_id)s
"""


@router.get("/families/{family_id}/media-flags", response_model=list[MediaFlag])
def list_flags(
    status: Status | None = None,
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn),
):
    """This family's flags, least similar first; optionally only one status."""
    return db.fetch_all(
        conn,
        SELECT + " AND (%(status)s::text IS NULL OR f.status = %(status)s) ORDER BY f.score",
        family_id=family_id,
        status=status,
    )


@router.post(
    "/families/{family_id}/media-flags/{flag_id}/decision",
    response_model=MediaFlag,
    dependencies=[Depends(refuse_in_public_demo)],
)
def decide(
    flag_id: str,
    body: Decision,
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn),
):
    """Record whether the voice note does belong to the photo (404 if not this family's)."""
    fid = parse_uuid(flag_id, "flag")
    row = db.execute(
        conn,
        """UPDATE media_flags SET status = %(decision)s, decided_at = now()
           WHERE family_id = %(family_id)s AND id = %(id)s RETURNING id""",
        family_id=family_id,
        id=fid,
        decision=body.decision,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="flag not found")
    return db.fetch_one(conn, SELECT + " AND f.id = %(id)s", family_id=family_id, id=fid)
