"""Baseline recall sessions: the fixed-hint static-RAG baseline and recall attempt logging.

GET  /families/{id}/baseline/next-cue        next memory (seeded round-robin, per session) + hints
POST /families/{id}/sessions                 start a session (kind = baseline | adaptive)
POST /families/{id}/sessions/{sid}/attempts  record hint level, outcome, resonance
POST /families/{id}/sessions/{sid}/end       end a session with a stop reason

The adaptive next cue is in adaptive.py; it reuses the helpers here.
Attempts feed the adaptive policy's history features; simulated sessions with the same
columns train the recall model. `resonance` is the
high / medium / low engagement rating requested in TF feedback.
"""

from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator

import hints
import queries
from deps import get_conn, parse_uuid, require_family
from reminisce_common import db, policy
from reminisce_common.config import get_settings

router = APIRouter(tags=["sessions"])


class SessionCreate(BaseModel):
    kind: Literal["baseline", "adaptive"] = "baseline"


class AttemptCreate(BaseModel):
    event_id: str
    hint_level: int = Field(ge=0, le=3)  # the level the cue ended at
    # The level it started at (None from older clients); hints only go up during a cue.
    start_hint_level: int | None = Field(default=None, ge=0, le=3)
    outcome: Literal["unaided", "hinted", "missed", "incorrect"] | None = None
    resonance: Literal["high", "medium", "low"] | None = None
    response_latency_ms: int | None = Field(default=None, ge=0, le=3_600_000)  # at most 1 hour

    @model_validator(mode="after")
    def _start_not_above_end(self):
        """A cue cannot end at a lower hint level than it started at."""
        if self.start_hint_level is not None and self.start_hint_level > self.hint_level:
            raise ValueError("start_hint_level must be <= hint_level")
        return self


class SessionEnd(BaseModel):
    stop_reason: str = Field(default="completed", max_length=200)


def cueable_events(conn, family_id: str) -> list[str]:
    """Ids of the family's memories that have at least one verified fact (hints need one)."""
    rows = db.fetch_all(
        conn,
        """SELECT e.id FROM memory_events e
           WHERE e.family_id = %(family_id)s
             AND EXISTS (SELECT 1 FROM facts f WHERE f.event_id = e.id AND f.verified
                         AND f.retired_at IS NULL)""",
        family_id=family_id,
    )
    return [str(r["id"]) for r in rows]


def baseline_choice(conn, family_id: str, session_id: str | None = None) -> tuple[str, int, int]:
    """(event id, position, total) of the next memory in the fixed seeded order.

    With a session the position counts only that session's attempts, so every session starts
    at memory 1. Without one (older clients) it counts all of the family's attempts.
    """
    events = cueable_events(conn, family_id)
    if not events:
        raise HTTPException(status_code=404, detail="no memories with verified facts yet")
    order = policy.round_robin_order(events, get_settings().baseline_seed, family_id)
    shown = db.fetch_one(
        conn,
        """SELECT count(*) AS n FROM recall_attempts
           WHERE family_id = %(family_id)s
             AND (%(session)s::uuid IS NULL OR session_id = %(session)s::uuid)""",
        family_id=family_id,
        session=session_id,
    )["n"]
    return order[shown % len(order)], shown % len(order) + 1, len(order)


def cue_payload(conn, family_id: str, event_id: str) -> dict:
    """Title, photo and the 4-level hint ladder (verified facts only) for one memory."""
    [memory] = queries.memories(conn, family_id, event_id)
    facts = db.fetch_all(
        conn,
        """SELECT field, value, verified, conflict_group FROM facts
           WHERE family_id = %(family_id)s AND event_id = %(id)s::uuid
             AND retired_at IS NULL""",
        family_id=family_id,
        id=event_id,
    )
    photo = next((m for m in memory["media"] if m["kind"] == "photo"), None)
    return {
        "event_id": event_id,
        "title": memory["title"],
        "photo_url": photo["url"] if photo else None,
        "hints": hints.build_hint_ladder(facts, queries.focal_name(conn, family_id)),
    }


BASELINE_LABEL = "Fixed-hint static-RAG baseline (no adaptivity)"


@router.get("/families/{family_id}/baseline/next-cue")
def next_cue(
    session_id: str | None = Query(None, description="The running baseline session, if any"),
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Pick the next memory in a fixed seeded order and return its fixed hint ladder."""
    if session_id is not None:
        session_id = str(_require_session(conn, family_id, session_id)["id"])
    event_id, position, total = baseline_choice(conn, family_id, session_id)
    return {
        "mode": "baseline",
        "label": BASELINE_LABEL,
        "position": position,
        "total": total,
        **cue_payload(conn, family_id, event_id),
    }


@router.post("/families/{family_id}/sessions", status_code=201)
def start_session(
    body: SessionCreate,
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Start a recall session for this family."""
    row = db.execute(
        conn,
        """INSERT INTO sessions (family_id, kind) VALUES (%(family_id)s, %(kind)s)
           RETURNING id, kind, started_at""",
        family_id=family_id,
        kind=body.kind,
    )
    return {**row, "id": str(row["id"]), "family_id": family_id}


def _require_session(conn, family_id: str, session_id: str) -> dict:
    """The session row, or 404 if it does not exist in this family."""
    row = db.fetch_one(
        conn,
        "SELECT * FROM sessions WHERE family_id = %(family_id)s AND id = %(id)s::uuid",
        family_id=family_id,
        id=parse_uuid(session_id, "session"),
    )
    if row is None:
        raise HTTPException(status_code=404, detail="session not found")
    return row


@router.post("/families/{family_id}/sessions/{session_id}/attempts", status_code=201)
def record_attempt(
    session_id: str,
    body: AttemptCreate,
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Record one cue: which memory, how many hints, what happened, how it resonated."""
    session = _require_session(conn, family_id, session_id)
    if session["ended_at"] is not None:
        raise HTTPException(status_code=409, detail="session already ended")
    event = db.fetch_one(
        conn,
        "SELECT id FROM memory_events WHERE family_id = %(family_id)s AND id = %(id)s::uuid",
        family_id=family_id,
        id=parse_uuid(body.event_id, "memory"),
    )
    if event is None:
        raise HTTPException(status_code=404, detail="memory not found")
    row = db.execute(
        conn,
        """INSERT INTO recall_attempts (session_id, family_id, event_id, hint_level,
                                        start_hint_level, outcome, resonance,
                                        response_latency_ms, days_since_last_attempt)
           VALUES (%(session)s, %(family_id)s, %(event)s, %(hint)s, %(start)s, %(outcome)s,
                   %(resonance)s, %(latency)s,
                   (SELECT EXTRACT(EPOCH FROM now() - max(created_at)) / 86400
                    FROM recall_attempts
                    WHERE family_id = %(family_id)s AND event_id = %(event)s))
           RETURNING *""",
        family_id=family_id,
        session=session["id"],
        event=event["id"],
        hint=body.hint_level,
        start=body.start_hint_level,  # stored for audit / future training; not read back yet
        outcome=body.outcome,
        resonance=body.resonance,
        latency=body.response_latency_ms,
    )
    return {k: str(v) if k in ("id", "session_id", "event_id") else v for k, v in row.items()}


# What the app sends; on the public demo anything else is stored as "other", so strangers cannot
# leave free text in the shared database (as for scheduled sessions' notes).
STOP_REASONS = {"completed", "page closed", "left the session view"}


@router.post("/families/{family_id}/sessions/{session_id}/end")
def end_session(
    session_id: str,
    body: SessionEnd,
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Mark a session as ended with a stop reason."""
    _require_session(conn, family_id, session_id)
    row = db.execute(
        conn,
        """UPDATE sessions SET ended_at = COALESCE(ended_at, now()),
                  stop_reason = COALESCE(stop_reason, %(reason)s)
           WHERE family_id = %(family_id)s AND id = %(id)s::uuid
           RETURNING id, ended_at, stop_reason""",
        family_id=family_id,
        id=session_id,
        reason=body.stop_reason
        if not get_settings().public_demo or body.stop_reason in STOP_REASONS
        else "other",
    )
    return {**row, "id": str(row["id"])}
