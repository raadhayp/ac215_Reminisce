"""Planned practice sessions and the suggested next date. No reminders are sent (M5).

GET   /families/{id}/schedule              planned sessions, soonest first
POST  /families/{id}/schedule              plan a session {scheduled_for, kind?, created_by?, note?}
PATCH /families/{id}/schedule/{sid}        {status?: scheduled|done|cancelled, session_id?}
GET   /families/{id}/schedule/suggested    next suggested date and which memories are due (?tz=)

The suggestion rule (documented in docs/api.md):
- date: today in the caller's time zone (?tz=, default UTC), but at least MIN_GAP_DAYS after
  the last practice session (spacing);
- due memories: the adaptive policy's coverage rule (never practiced, or not practiced in the
  last COVERAGE_WINDOW - 1 = 4 sessions), plus memories whose predicted p of unaided recall is
  below the policy's TARGET_P (0.6) when recall-service is available. Overdue first (most
  overdue first), then lowest p.

Scheduling is allowed with PUBLIC_DEMO=true, like recall sessions ("Start now" links a plan to
a new session), but the free-text fields (created_by, note) are not stored there, so strangers
cannot leave text on the public demo.
"""

from datetime import UTC, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

import clinician
import sessions
from deps import get_conn, parse_uuid, require_family
from reminisce_common import db
from reminisce_common.config import get_settings
from reminisce_common.policy import COVERAGE_WINDOW, TARGET_P

router = APIRouter(tags=["schedule"])

MIN_GAP_DAYS = 2  # spacing: at least two days between practice sessions


class ScheduleCreate(BaseModel):
    scheduled_for: datetime
    kind: Literal["baseline", "adaptive"] = "adaptive"
    created_by: str | None = Field(default=None, max_length=100)
    note: str | None = Field(default=None, max_length=500)


class ScheduleUpdate(BaseModel):
    status: Literal["scheduled", "done", "cancelled"] | None = None
    session_id: str | None = None  # link to the session that was run (null unlinks)


def _out(row: dict) -> dict:
    """A scheduled_sessions row as JSON (uuids as strings)."""
    return {
        **row,
        "id": str(row["id"]),
        "session_id": str(row["session_id"]) if row["session_id"] else None,
    }


@router.get("/families/{family_id}/schedule")
def list_schedule(
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Every planned session of the family (including done and cancelled), soonest first."""
    rows = db.fetch_all(
        conn,
        """SELECT * FROM scheduled_sessions WHERE family_id = %(family_id)s
           ORDER BY scheduled_for, created_at""",
        family_id=family_id,
    )
    return [_out(r) for r in rows]


@router.post("/families/{family_id}/schedule", status_code=201)
def create_schedule(
    body: ScheduleCreate,
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Plan a practice session. In the public demo the free-text fields are dropped."""
    demo = get_settings().public_demo
    row = db.execute(
        conn,
        """INSERT INTO scheduled_sessions (family_id, scheduled_for, kind, created_by, note)
           VALUES (%(family_id)s, %(at)s, %(kind)s, %(by)s, %(note)s) RETURNING *""",
        family_id=family_id,
        at=body.scheduled_for,
        kind=body.kind,
        by=None if demo else body.created_by,
        note=None if demo else body.note,
    )
    return _out(row)


@router.patch("/families/{family_id}/schedule/{schedule_id}")
def update_schedule(
    schedule_id: str,
    body: ScheduleUpdate,
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Cancel, mark done, or link the session that was run (it must be this family's)."""
    fields = body.model_fields_set
    if not fields:
        raise HTTPException(status_code=422, detail="nothing to update: send status or session_id")
    session_id = body.session_id
    if session_id is not None:
        session_id = str(sessions._require_session(conn, family_id, session_id)["id"])
    row = db.execute(
        conn,
        """UPDATE scheduled_sessions
           SET status = COALESCE(%(status)s, status),
               session_id = CASE WHEN %(link)s THEN %(session)s::uuid ELSE session_id END,
               updated_at = now()
           WHERE family_id = %(family_id)s AND id = %(id)s::uuid RETURNING *""",
        family_id=family_id,
        id=parse_uuid(schedule_id, "scheduled session"),
        status=body.status,
        link="session_id" in fields,
        session=session_id,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="scheduled session not found")
    return _out(row)


def _reason(memory: dict, p: float | None) -> str:
    """Why a memory is due, in practice wording."""
    if memory["sessions_since_cued"] is None:
        return "not practiced yet"
    if memory["overdue"]:
        return f"not practiced in the last {COVERAGE_WINDOW - 1} sessions"
    return f"predicted recall {p:.2f} is below {TARGET_P}"


@router.get("/families/{family_id}/schedule/suggested")
def suggested(
    tz: str = Query("UTC", max_length=64, description="The family member's IANA time zone"),
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """The next suggested practice date and the memories due then (rule in the module doc).

    The date is the family member's local date in `tz` (UTC when not sent, for older clients),
    so late evening in the US does not already suggest tomorrow.
    """
    try:
        zone = ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"unknown time zone {tz!r}") from exc
    practice = clinician.practice_sessions(conn, family_id)
    memories = clinician.memory_status(conn, family_id, practice)
    preds, model_version = clinician.predicted_p(conn, family_id, "schedule_suggested")
    due = [
        {**m, "p": preds.get(m["event_id"]), "reason": _reason(m, preds.get(m["event_id"]))}
        for m in memories
        if m["overdue"] or preds.get(m["event_id"], 1.0) < TARGET_P
    ]
    # Most overdue first (never practiced first of all), then lowest p.
    due.sort(
        key=lambda m: (
            not m["overdue"],
            -(m["sessions_since_cued"] or 10**6) if m["overdue"] else 0,
            m["p"] if m["p"] is not None else 1.0,
            m["title"],
        )
    )
    now = datetime.now(UTC)
    last = practice[-1]["started_at"] if practice else None
    today = now.astimezone(zone).date()
    date = (
        max(today, (last + timedelta(days=MIN_GAP_DAYS)).astimezone(zone).date()) if last else today
    )
    upcoming = db.fetch_one(
        conn,
        """SELECT * FROM scheduled_sessions
           WHERE family_id = %(family_id)s AND status = 'scheduled' AND scheduled_for >= %(now)s
           ORDER BY scheduled_for LIMIT 1""",
        family_id=family_id,
        now=now,
    )
    message = None
    if not memories:
        message = "Add memories with family-confirmed details before planning practice."
    elif not due:
        message = "Every memory was practiced recently; any day from the suggested date is fine."
    return {
        "suggested_date": date.isoformat(),
        "last_session_at": last,
        "min_gap_days": MIN_GAP_DAYS,
        "due": due,
        # null when there is nothing to predict for, so the UI never calls that an outage
        "model_available": (model_version is not None) if memories else None,
        "model_version": model_version,
        "next_scheduled": _out(upcoming) if upcoming else None,
        "message": message,
    }
