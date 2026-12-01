"""Turn reviewed follow-up scores into real `sessions` + `recall_attempts` rows.

Three steps, each small enough to test on its own:
- attempts_from_review: review.csv rows + call timing -> one attempt dict per memory
- write_outputs: attempts.parquet + manifest.json (the DVC artifact, aggregates in the manifest)
- load_to_db: sessions, recall_attempts and unverified 'transcript' facts in Postgres

Timing choices (documented in docs/collection/followup_results.md):
- A call starts at (recording file timestamp - recording length): Zoom writes the file when the
  call ends. Each attempt's created_at is the call start plus the moment its photo was shown,
  because the recall-model features are computed from created_at.
- days_since_last_attempt is the gap to the first pilot session. The protocol leaves it empty
  on a memory's first logged attempt, but the first session (description + recording) was
  the last time the person deliberately went over the memory, which is what the gap means.
  Only the first session's date is known, so its time is taken as 12:00 US Eastern.
"""

import datetime as dt
import hashlib
import json
from pathlib import Path
from zoneinfo import ZoneInfo

OUTCOMES = {"unaided", "hinted", "missed", "incorrect"}
RESONANCES = {"high", "medium", "low", ""}
FIRST_SESSION_TIME = dt.time(12, 0, tzinfo=ZoneInfo("America/New_York"))
PARQUET_COLUMNS = (
    "family_id",
    "external_ref",
    "memory_index",
    "order_shown",
    "session_started_at",
    "session_ended_at",
    "created_at",
    "hint_level",
    "outcome",
    "resonance",
    "response_latency_ms",
    "days_since_last_attempt",
    "facts_total",
    "facts_recalled",
    "facts_dropped",
    "new_details",
    "links_to_other_memories",
    "saw_notes",
    "scored_by",
)


class ReviewError(ValueError):
    """A review.csv row that cannot be loaded as it is."""


def call_window(call: dict) -> tuple[dt.datetime, dt.datetime]:
    """(start, end) of one call from the recording's file timestamp and length."""
    end = dt.datetime.fromisoformat(call["file_stamped_at"].replace("Z", "+00:00"))
    return end - dt.timedelta(seconds=call["duration_s"]), end


def _int_or_none(value: str) -> int | None:
    return int(float(value)) if str(value).strip() not in ("", "None") else None


def attempt_from_row(row: dict, call: dict) -> dict:
    """Validate one review.csv row and add timing; raises ReviewError on a bad value."""
    where = f"{row['family_id']} memory {row['memory_index']}"
    hint, outcome, resonance = int(row["hint_level"]), row["outcome"].strip(), row["resonance"]
    if not 0 <= hint <= 3:
        raise ReviewError(f"{where}: hint_level must be 0-3")
    if outcome not in OUTCOMES:
        raise ReviewError(f"{where}: outcome must be one of {sorted(OUTCOMES)}")
    if row["saw_notes"].strip().lower() not in ("yes", "no"):
        raise ReviewError(f"{where}: saw_notes must be yes or no")
    if resonance not in RESONANCES:
        raise ReviewError(f"{where}: resonance must be high, medium, low or empty")
    # missed/incorrect keep the level actually reached: calls may have moved on before level 3.
    if (outcome == "unaided" and hint != 0) or (outcome == "hinted" and hint == 0):
        raise ReviewError(f"{where}: unaided means hint_level 0, hinted means 1-3")
    start, end = call_window(call)
    first = dt.datetime.combine(
        dt.date.fromisoformat(call["first_session_date"]), FIRST_SESSION_TIME
    )
    created = start + dt.timedelta(seconds=float(row["segment_start_s"]))
    recalled, total = int(row["facts_recalled"]), int(row["facts_total"])
    return {
        "family_id": row["family_id"],
        "external_ref": f"{row['family_id']}:{int(row['memory_index']) - 1}",
        "memory_index": int(row["memory_index"]),
        "order_shown": int(row["order_shown"]),
        "session_started_at": start,
        "session_ended_at": end,
        "created_at": created,
        "hint_level": hint,
        "outcome": outcome,
        "resonance": resonance or None,
        "response_latency_ms": _int_or_none(row["response_latency_ms"]),
        "days_since_last_attempt": (created - first).total_seconds() / 86400,
        "facts_total": total,
        "facts_recalled": recalled,
        "facts_dropped": total - recalled,
        "new_details": int(row["new_details"]),
        "new_detail_texts": [t.strip() for t in row["new_detail_texts"].split(";") if t.strip()],
        "links_to_other_memories": int(row["links_to_other_memories"]),
        "saw_notes": row["saw_notes"].strip().lower() == "yes",
        "scored_by": "human" if row["confirmed"].strip().lower() == "yes" else row["scored_by"],
    }


def attempts_from_review(
    rows: list[dict], calls: dict[str, dict], allow_unconfirmed: bool = False
) -> list[dict]:
    """Every review row as an attempt. Unconfirmed rows are refused unless allowed (dry run)."""
    pending = [r for r in rows if r["confirmed"].strip().lower() != "yes"]
    if pending and not allow_unconfirmed:
        raise ReviewError(
            f"{len(pending)} row(s) not confirmed; set confirmed=yes after checking each one"
        )
    return [attempt_from_row(r, calls[r["family_id"]]) for r in rows]


def write_outputs(attempts: list[dict], out_dir: Path) -> dict:
    """Write attempts.parquet (+ new_details.json with the detail texts) and manifest.json.

    The parquet holds scores and counts only; the new-detail texts (personal) sit in their own
    file so the counts can be shared without them. Returns the manifest.
    """
    import pyarrow as pa
    import pyarrow.parquet as pq

    out_dir.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pylist([{c: a[c] for c in PARQUET_COLUMNS} for a in attempts])
    pq.write_table(table, out_dir / "attempts.parquet")
    details = {a["external_ref"]: a["new_detail_texts"] for a in attempts if a["new_detail_texts"]}
    (out_dir / "new_details.json").write_text(json.dumps(details, indent=1, sort_keys=True))
    by = sorted({a["scored_by"] for a in attempts})
    manifest = {
        "kind": "pilot follow-up recall attempts (wave 2)",
        "n_attempts": len(attempts),
        "n_families": len({a["family_id"] for a in attempts}),
        "scored_by": by[0] if len(by) == 1 else "mixed:" + ",".join(by),
        "sha256": hashlib.sha256((out_dir / "attempts.parquet").read_bytes()).hexdigest(),
        "columns": list(PARQUET_COLUMNS),
        "written_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


EVENT_SQL = """
SELECT em.event_id FROM media_items m JOIN event_media em ON em.media_item_id = m.id
WHERE m.family_id = %(family_id)s AND m.kind = 'photo'
  AND m.family_notes->>'external_ref' = %(ref)s
LIMIT 1
"""


def load_to_db(conn, attempts: list[dict]) -> dict:
    """Write one completed session per call, one recall_attempt per memory, and each new
    detail as an unverified source='transcript' fact. Idempotent: a session already stored for
    the same family and start time is reused, and its attempts and facts are not duplicated.

    Memories must already be in the graph (run after the processor). A memory that is not
    found is skipped and counted, never invented.
    """
    from reminisce_common import db

    counts = {"sessions": 0, "attempts": 0, "facts": 0, "missing_events": 0}
    for family_id in sorted({a["family_id"] for a in attempts}):
        rows = [a for a in attempts if a["family_id"] == family_id]
        session = db.fetch_one(
            conn,
            "SELECT id FROM sessions WHERE family_id = %(family_id)s AND started_at = %(start)s",
            family_id=family_id,
            start=rows[0]["session_started_at"],
        )
        if session is None:
            session = db.execute(
                conn,
                """INSERT INTO sessions (family_id, kind, started_at, ended_at, stop_reason)
                   VALUES (%(family_id)s, 'baseline', %(start)s, %(end)s, 'completed')
                   RETURNING id""",
                family_id=family_id,
                start=rows[0]["session_started_at"],
                end=rows[0]["session_ended_at"],
            )
            counts["sessions"] += 1
        for a in rows:
            event = db.fetch_one(conn, EVENT_SQL, family_id=family_id, ref=a["external_ref"])
            if event is None:
                counts["missing_events"] += 1
                continue
            counts["attempts"] += _insert_attempt(conn, session["id"], event["event_id"], a)
            for text in a["new_detail_texts"]:
                counts["facts"] += _insert_detail(conn, family_id, event["event_id"], text)
    return counts


def _insert_attempt(conn, session_id, event_id, a: dict) -> int:
    """Insert one recall_attempt unless the session already has one for this memory."""
    from reminisce_common import db

    row = db.execute(
        conn,
        """INSERT INTO recall_attempts (session_id, family_id, event_id, hint_level, outcome,
                                        resonance, response_latency_ms,
                                        days_since_last_attempt, created_at)
           SELECT %(s)s, %(family_id)s, %(e)s, %(h)s, %(o)s, %(r)s, %(lat)s, %(gap)s, %(at)s
           WHERE NOT EXISTS (SELECT 1 FROM recall_attempts
                             WHERE family_id = %(family_id)s AND session_id = %(s)s
                               AND event_id = %(e)s)
           RETURNING id""",
        family_id=a["family_id"],
        s=session_id,
        e=event_id,
        h=a["hint_level"],
        o=a["outcome"],
        r=a["resonance"],
        lat=a["response_latency_ms"],
        gap=a["days_since_last_attempt"],
        at=a["created_at"],
    )
    return int(row is not None)


def _insert_detail(conn, family_id: str, event_id, text: str) -> int:
    """A detail first mentioned in the follow-up: stored unverified, never as a family fact."""
    from reminisce_common import db

    row = db.execute(
        conn,
        """INSERT INTO facts (family_id, event_id, field, value, source, verified)
           SELECT %(family_id)s, %(e)s, 'detail', %(v)s, 'transcript', false
           WHERE NOT EXISTS (SELECT 1 FROM facts WHERE family_id = %(family_id)s
                             AND event_id = %(e)s AND field = 'detail' AND value = %(v)s
                             AND source = 'transcript')
           RETURNING id""",
        family_id=family_id,
        e=event_id,
        v=text,
    )
    return int(row is not None)
