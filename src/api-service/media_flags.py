"""Photos whose voice note may belong to another photo, for a family member to check.

GET  /families/{id}/media-flags                  flags logged by the processor's media check
POST /families/{id}/media-flags/{fid}/decision   mark one "ok" (it matches) or "wrong"

The processor flags two photos of one family whose voice notes fit each other's photos better
than their own (MEDIA_MISMATCH_MARGIN). A flag by itself changes nothing in the memory graph;
"wrong" detaches the photo's voice notes from its memory, "ok" only clears the flag.

"ok" clears the flag. "wrong" detaches the photo's voice notes from the photo's memory: their
event_media links are removed, and the details they gave are retired as 'wrong_photo' (facts
from a voice note processed on its own, and transcript facts made together with the photo),
so the chunk, hints, recall features and review queue stop using them. Nothing is deleted.
The memory's title and summary, which the model wrote from the voice note too, stay as they
are; the chunk labels the summary unverified. A flag is decided once (409 after that).
"""

import logging
from datetime import datetime
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from deps import get_conn, parse_uuid, refuse_in_public_demo, require_family
from reminisce_common import db
from reminisce_common.chunks import rebuild_chunk
from review import settle_conflicts

router = APIRouter(tags=["media-flags"])
logger = logging.getLogger("api-service")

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
    """Record whether the voice note belongs to the photo and act on it (see above).

    404 if the flag is not this family's, 409 if it was already decided. The photo's memory
    chunk is rebuilt after "wrong".
    """
    fid = parse_uuid(flag_id, "flag")
    flag = db.fetch_one(
        conn, SELECT + " AND f.id = %(id)s FOR UPDATE OF f", family_id=family_id, id=fid
    )
    if flag is None:
        raise HTTPException(status_code=404, detail="flag not found")
    if flag["status"] != "pending":
        raise HTTPException(status_code=409, detail="this check was already answered")
    db.execute(
        conn,
        """UPDATE media_flags SET status = %(decision)s, decided_at = now()
           WHERE family_id = %(family_id)s AND id = %(id)s""",
        family_id=family_id,
        id=fid,
        decision=body.decision,
    )
    if body.decision == "wrong" and flag["event_id"]:
        _detach_voice(conn, family_id, flag["event_id"], flag["media_item_id"])
    return db.fetch_one(conn, SELECT + " AND f.id = %(id)s", family_id=family_id, id=fid)


def _detach_voice(conn: psycopg.Connection, family_id: str, event_id: str, photo_id: str) -> None:
    """Retire the facts the photo's voice notes gave its memory and unlink the voice notes."""
    params = {"family_id": family_id, "event": event_id, "photo": photo_id}
    # From a voice note processed on its own (its own media id), or a transcript fact made
    # together with the photo (stored under the photo's id).
    retired = db.fetch_all(
        conn,
        """UPDATE facts SET retired_at = now(), retired_reason = 'wrong_photo'
           WHERE family_id = %(family_id)s AND event_id = %(event)s AND retired_at IS NULL
             AND (media_item_id IN (SELECT id FROM media_items
                                    WHERE family_id = %(family_id)s
                                      AND parent_media_id = %(photo)s AND kind = 'audio')
                  OR (media_item_id = %(photo)s AND source = 'transcript'))
           RETURNING field, conflict_group::text""",
        **params,
    )
    settle_conflicts(conn, family_id, retired)
    db.execute(
        conn,
        """DELETE FROM event_media
           WHERE event_id = %(event)s
             AND media_item_id IN (SELECT id FROM media_items
                                   WHERE family_id = %(family_id)s
                                     AND parent_media_id = %(photo)s AND kind = 'audio')""",
        **params,
    )
    rebuild_chunk(conn, family_id, event_id, None, logger, photo_id)
