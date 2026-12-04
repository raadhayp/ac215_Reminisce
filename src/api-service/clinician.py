"""Recall-support progress per family and per memory: practice report cards, not health scores.

GET /families/{id}/progress                       a report card per practice session, trends
                                                  over sessions, and where each memory stands
GET /families/{id}/memories/{event_id}/history    one memory's attempts over time, sessions
                                                  since it was practised, its predicted p now

Sessions are scored with reminisce_common.scoring, the evaluator's definitions (credit scale,
hint cost, resonance shares, coverage, composite). A practice session is a session with at
least one recall attempt; sessions that were started and left without a cue are skipped, so
they neither get a card nor count towards "sessions since practised".
"""

import logging
from statistics import linear_regression

import psycopg
from fastapi import APIRouter, Depends, HTTPException

import adaptive
import sessions
from deps import get_conn, parse_uuid, require_family
from reminisce_common import db, scoring
from reminisce_common.logging import log
from reminisce_common.policy import Candidate, is_overdue

router = APIRouter(tags=["clinician"])
logger = logging.getLogger("api-service")

EMPTY_MESSAGE = "No practice sessions yet. Start one in the Session view to see progress here."


def _r(x: float | None) -> float | None:
    """Round for the JSON payload (None stays None)."""
    return None if x is None else round(x, 4)


def practice_sessions(conn, family_id: str) -> list[dict]:
    """The family's sessions with at least one attempt, oldest first, each with its attempts."""
    rows = db.fetch_all(
        conn,
        """SELECT s.id::text AS session_id, s.kind, s.started_at, s.ended_at, s.stop_reason,
                  a.event_id::text AS event_id, a.hint_level, a.outcome, a.resonance,
                  a.response_latency_ms, a.created_at
           FROM sessions s JOIN recall_attempts a ON a.session_id = s.id
           WHERE s.family_id = %(family_id)s AND a.family_id = %(family_id)s
           ORDER BY s.started_at, s.id, a.created_at""",
        family_id=family_id,
    )
    grouped: dict[str, dict] = {}
    for r in rows:
        s = grouped.setdefault(
            r["session_id"],
            {k: r[k] for k in ("session_id", "kind", "started_at", "ended_at", "stop_reason")},
        )
        s.setdefault("attempts", []).append(r)
    return list(grouped.values())


def memory_status(conn, family_id: str, practice: list[dict]) -> list[dict]:
    """Where each cueable memory stands: attempts, last outcome, sessions since practised.

    `sessions_since_cued` is counted as the adaptive policy counts it (from the next session):
    1 = practised in the most recent session, None = never practised. `overdue` is the
    policy's coverage rule (never practised, or not in the last COVERAGE_WINDOW - 1 sessions).
    """
    cueable = set(sessions.cueable_events(conn, family_id))
    titles = db.fetch_all(
        conn,
        "SELECT id::text AS id, title FROM memory_events WHERE family_id = %(family_id)s",
        family_id=family_id,
    )
    out = []
    for event in sorted((t for t in titles if t["id"] in cueable), key=lambda t: t["title"]):
        mine = [
            (i, a)
            for i, s in enumerate(practice)
            for a in s["attempts"]
            if a["event_id"] == event["id"]
        ]
        since = len(practice) - mine[-1][0] if mine else None
        last = mine[-1][1] if mine else None
        out.append(
            {
                "event_id": event["id"],
                "title": event["title"],
                "attempts": len(mine),
                "last_practised_at": last["created_at"] if last else None,
                "last_outcome": last["outcome"] if last else None,
                "last_hint_level": last["hint_level"] if last else None,
                "sessions_since_cued": since,
                "overdue": is_overdue(Candidate(event["id"], 0.0, since)),
            }
        )
    return out


def _slope(values: list[float]) -> float | None:
    """Least-squares change per session (None with fewer than two sessions)."""
    if len(values) < 2:
        return None
    return _r(linear_regression(range(len(values)), values).slope)


def progress_report(conn, family_id: str) -> dict:
    """Report cards per practice session, a summary with trends, and the per-memory table."""
    practice = practice_sessions(conn, family_id)
    memories = memory_status(conn, family_id, practice)
    cov = scoring.coverage(
        [{a["event_id"] for a in s["attempts"]} for s in practice],
        [m["event_id"] for m in memories],
    )
    cards = []
    for i, (s, (ok, share)) in enumerate(zip(practice, cov, strict=True)):
        card = scoring.session_card(s["attempts"], ok)
        cards.append(
            {
                "session_id": s["session_id"],
                "number": i + 1,
                "kind": s["kind"],
                "started_at": s["started_at"],
                "ended_at": s["ended_at"],
                "stop_reason": s["stop_reason"],
                **{k: _r(v) if isinstance(v, float) else v for k, v in card.items()},
                "coverage_share": _r(share),
            }
        )
    all_cues = [a for s in practice for a in s["attempts"]]
    overall = scoring.session_card(all_cues, True) if all_cues else {}
    summary = {
        "sessions": len(cards),
        "cues": len(all_cues),
        "first_session_at": cards[0]["started_at"] if cards else None,
        "last_session_at": cards[-1]["started_at"] if cards else None,
        "unaided_rate": _r(overall.get("unaided_rate")),
        "mean_hint_level": _r(overall.get("mean_hint_level")),
        "recall_score": _r(overall.get("recall_score")),
        "resonance_high": _r(overall.get("resonance_high")),
        "resonance_medium": _r(overall.get("resonance_medium")),
        "resonance_low": _r(overall.get("resonance_low")),
        "memories": len(memories),
        "memories_practised": sum(m["attempts"] > 0 for m in memories),
        "memories_overdue": sum(m["overdue"] for m in memories),
        # Change per session (least squares over the cards); None until two sessions exist.
        "trend": {
            k: _slope([c[k] for c in cards])
            for k in ("unaided_rate", "mean_hint_level", "recall_score", "composite")
        },
    }
    return {
        "family_id": family_id,
        "sessions": cards,
        "summary": summary,
        "memories": memories,
        "message": None if cards else EMPTY_MESSAGE,
    }


def predicted_p(conn, family_id: str, step: str) -> tuple[dict[str, float], str | None]:
    """({event id: p of unaided recall now}, model version); ({}, None) on any failure.

    The history and suggestion views must never fail because the recall model is down or
    misbehaves, so every error is caught here and logged by type only.
    """
    try:
        state = adaptive.predictions(conn, family_id)
    except Exception as exc:  # p is optional: the history still renders without it
        log(
            logger,
            "predicted p unavailable",
            logging.WARNING,
            step=step,
            family_id=family_id,
            error=type(exc).__name__,
        )
        return {}, None
    return {m["event_id"]: m["p"] for m in state["memories"]}, state["model_version"]


@router.get("/families/{family_id}/progress")
def progress(
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Recall-support progress: a card per practice session, trends, and per-memory status."""
    return progress_report(conn, family_id)


@router.get("/families/{family_id}/memories/{event_id}/history")
def memory_history(
    event_id: str,
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """One memory's practice attempts over time and its predicted p now (null if unavailable)."""
    event = db.fetch_one(
        conn,
        """SELECT id::text AS id, title FROM memory_events
           WHERE family_id = %(family_id)s AND id = %(id)s::uuid""",
        family_id=family_id,
        id=parse_uuid(event_id, "memory"),
    )
    if event is None:
        raise HTTPException(status_code=404, detail="memory not found")
    practice = practice_sessions(conn, family_id)
    attempts = [
        {
            "session_id": s["session_id"],
            "session_number": i + 1,
            "session_kind": s["kind"],
            "at": a["created_at"],
            # The level the cue ended at (start_hint_level is stored but not shown here).
            "hint_level": a["hint_level"],
            "outcome": a["outcome"],
            "resonance": a["resonance"],
            "credit": scoring.cue_credit(a["outcome"], a["hint_level"]),
            "response_latency_ms": a["response_latency_ms"],
        }
        for i, s in enumerate(practice)
        for a in s["attempts"]
        if a["event_id"] == event["id"]
    ]
    status = next(
        (m for m in memory_status(conn, family_id, practice) if m["event_id"] == event["id"]),
        None,
    )
    preds, model_version = predicted_p(conn, family_id, "memory_history")
    return {
        "event_id": event["id"],
        "title": event["title"],
        "attempts": attempts,
        "sessions_since_cued": status["sessions_since_cued"] if status else None,
        "overdue": status["overdue"] if status else None,
        "p": preds.get(event["id"]),
        "model_version": model_version,
        "message": None if attempts else "Not practised yet.",
    }
