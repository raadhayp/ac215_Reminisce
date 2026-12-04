"""The adaptive recall session: recall model + shared policy, with a baseline fallback.

GET /families/{id}/adaptive/next-cue[?session_id=]   next memory, start hint level, predicted p
GET /families/{id}/recall-predictions                p of unaided recall for every memory

For each memory the API builds features from the memory graph and `recall_attempts` with
`reminisce_common.features.build_features` (the function training used), asks recall-service
for p, and lets `reminisce_common.policy.choose_next` (the function the evaluator used) pick the
memory. The start hint level is 0 (the open prompt) under the default ADAPTIVE_START_LEVELS=zero;
with "spec" it comes from p as well. If recall-service is unreachable, slow or returns an error,
the next cue comes from the fixed-hint baseline instead, marked "policy": "baseline_fallback",
and a warning is logged (counted by a log-based metric in Cloud Monitoring).
"""

import logging
import time
from datetime import UTC, datetime

import httpx
import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query

import sessions
from deps import get_conn, require_family
from reminisce_common import db
from reminisce_common.config import get_settings
from reminisce_common.features import Attempt, build_features, memory_infos_from_graph
from reminisce_common.logging import log
from reminisce_common.policy import Candidate, choose_next

router = APIRouter(tags=["adaptive"])
logger = logging.getLogger("api-service")

ADAPTIVE_LABELS = {
    "zero": "Adaptive: recall model picks the memory; every cue starts with the open prompt",
    "spec": "Adaptive: recall model picks the memory and the starting hint",
}


class RecallServiceError(Exception):
    """recall-service could not give predictions (down, slow, error status, bad reply)."""


def _day(ts: datetime) -> float:
    """A timestamp as fractional days since the Unix epoch (the features' time unit)."""
    return ts.timestamp() / 86400


def history(conn, family_id: str) -> tuple[list[Attempt], list[dict]]:
    """Past attempts (as feature-builder Attempts) and the family's sessions, oldest first.

    Only sessions with at least one attempt count: an abandoned, empty session must not make
    every memory look one session more overdue.
    """
    rows = db.fetch_all(
        conn,
        """SELECT event_id::text AS event_id, session_id::text AS session_id, hint_level,
                  outcome, created_at
           FROM recall_attempts WHERE family_id = %(family_id)s ORDER BY created_at""",
        family_id=family_id,
    )
    session_rows = db.fetch_all(
        conn,
        """SELECT s.id::text AS id FROM sessions s WHERE s.family_id = %(family_id)s
             AND EXISTS (SELECT 1 FROM recall_attempts a
                         WHERE a.family_id = s.family_id AND a.session_id = s.id)
           ORDER BY s.started_at, s.id""",
        family_id=family_id,
    )
    attempts = [
        Attempt(r["event_id"], _day(r["created_at"]), r["hint_level"], r["outcome"]) for r in rows
    ]
    return attempts, [
        {**s, "attempts": [r for r in rows if r["session_id"] == s["id"]]} for s in session_rows
    ]


def predict(rows: list[dict]) -> tuple[list[tuple[float, float | None]], str]:
    """Batch prediction from recall-service: ([(p, half_life_days)], model_version).

    Any reply we cannot use (wrong shape, wrong length, p not a probability) raises
    RecallServiceError, like a timeout, so the caller falls back to the baseline.
    """
    settings = get_settings()
    if not settings.recall_service_url:
        raise RecallServiceError("RECALL_SERVICE_URL is not set")
    try:
        response = httpx.post(
            f"{settings.recall_service_url.rstrip('/')}/predict",
            json={"instances": rows},
            timeout=settings.recall_timeout_s,
        )
        response.raise_for_status()
        body = response.json()
        preds = [(float(pred["p"]), pred.get("half_life_days")) for pred in body["predictions"]]
        if len(preds) != len(rows):
            raise ValueError(f"{len(preds)} predictions for {len(rows)} memories")
        if not all(0.0 <= p <= 1.0 for p, _ in preds):  # also rejects NaN
            raise ValueError("p outside [0, 1]")
        return preds, str(body["model_version"])
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise RecallServiceError(f"{type(exc).__name__}: {exc}") from exc


def predictions(conn, family_id: str, session_id: str | None = None) -> dict:
    """Predicted p for every cueable memory, plus what the policy needs about each one."""
    cueable = set(sessions.cueable_events(conn, family_id))
    infos = [m for m in memory_infos_from_graph(conn, family_id) if m.memory_id in cueable]
    if not infos:
        raise HTTPException(status_code=404, detail="no memories with verified facts yet")
    attempts, session_list = history(conn, family_id)
    ids = [s["id"] for s in session_list]
    # Session index of "now": the given session, or the next one if none is given.
    current = ids.index(session_id) if session_id in ids else len(ids)
    last_cued: dict[str, int] = {}
    for i, s in enumerate(session_list[:current]):
        for a in s["attempts"]:
            last_cued[a["event_id"]] = i
    cued_now = (
        {a["event_id"] for a in session_list[current]["attempts"]} if current < len(ids) else set()
    )
    now = datetime.now(UTC)
    rows = [build_features(m, attempts, _day(now), now.year) for m in infos]
    preds, version = predict(rows)
    memories = [
        {
            "event_id": m.memory_id,
            "p": round(p, 4),
            "half_life_days": half_life,
            "sessions_since_cued": current - last_cued[m.memory_id]
            if m.memory_id in last_cued
            else None,
            "cued_this_session": m.memory_id in cued_now,
        }
        for m, (p, half_life) in zip(infos, preds, strict=True)
    ]
    return {"model_version": version, "memories": memories}


@router.get("/families/{family_id}/recall-predictions")
def recall_predictions(
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """p of unaided recall right now for every memory (503 if recall-service is down)."""
    try:
        return predictions(conn, family_id)
    except RecallServiceError as exc:
        log(
            logger,
            "recall-service unavailable",
            logging.WARNING,
            step="recall_predictions",
            family_id=family_id,
            error=str(exc),
        )
        raise HTTPException(status_code=503, detail="recall model unavailable") from exc


@router.get("/families/{family_id}/adaptive/next-cue")
def adaptive_next_cue(
    session_id: str | None = Query(None, description="The running adaptive session, if any"),
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Next memory and start hint level from the recall model; baseline if it is unavailable."""
    if session_id is not None:
        session = sessions._require_session(conn, family_id, session_id)
        if session["ended_at"] is not None:
            raise HTTPException(status_code=409, detail="session already ended")
        session_id = str(session["id"])
    start = time.perf_counter()
    try:
        state = predictions(conn, family_id, session_id)
    except RecallServiceError as exc:
        event_id, position, total = sessions.baseline_choice(conn, family_id, session_id)
        log(
            logger,
            "adaptive fallback to baseline",
            logging.WARNING,
            step="adaptive_fallback",
            family_id=family_id,
            error=str(exc),
        )
        return {
            "mode": "adaptive",
            "policy": "baseline_fallback",
            "label": sessions.BASELINE_LABEL + " (recall model unavailable)",
            "position": position,
            "total": total,
            "start_hint_level": 0,
            "p": None,
            "model_version": None,
            **sessions.cue_payload(conn, family_id, event_id),
        }
    candidates = [
        Candidate(m["event_id"], m["p"], m["sessions_since_cued"]) for m in state["memories"]
    ]
    cued = {m["event_id"] for m in state["memories"] if m["cued_this_session"]}
    choice = choose_next(candidates, cued)
    if choice is None:
        raise HTTPException(409, "every memory was cued in this session; end it and start another")
    chosen, level = choice
    if get_settings().adaptive_start_levels == "zero":
        level = 0
    log(
        logger,
        "adaptive cue",
        step="adaptive_next_cue",
        family_id=family_id,
        model=state["model_version"],
        p=chosen.p,
        start_hint_level=level,
        duration_ms=round((time.perf_counter() - start) * 1000, 1),
    )
    return {
        "mode": "adaptive",
        "policy": "adaptive",
        "label": ADAPTIVE_LABELS[get_settings().adaptive_start_levels],
        "position": len(cued) + 1,
        "total": len(candidates),
        "start_hint_level": level,
        "start_levels": get_settings().adaptive_start_levels,
        "p": chosen.p,
        "sessions_since_cued": chosen.sessions_since_cued,
        "model_version": state["model_version"],
        **sessions.cue_payload(conn, family_id, chosen.memory_id),
    }
