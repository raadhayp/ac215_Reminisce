"""simulate-to-db: simulated sessions land in Postgres for ingested families, nothing else."""

import datetime as dt
import json

from reminisce_common import db
from simulator.to_db import STOP_REASON, write_seed_sessions


def _ingest(conn, family_id: str, refs: list[str]) -> dict[str, str]:
    """Insert a family and one memory event per dataset key; returns key -> event id."""
    db.execute(
        conn, "INSERT INTO families (id, name) VALUES (%(family_id)s, 'T')", family_id=family_id
    )
    out = {}
    for ref in refs:
        event = db.execute(
            conn,
            """INSERT INTO memory_events (family_id, title, summary)
               VALUES (%(family_id)s, %(ref)s, '') RETURNING id::text AS id""",
            family_id=family_id,
            ref=ref,
        )
        media = db.execute(
            conn,
            """INSERT INTO media_items (family_id, kind, uri, sha256, source, family_notes)
               VALUES (%(family_id)s, 'photo', %(ref)s, %(ref)s, 'synthetic', %(notes)s)
               RETURNING id""",
            family_id=family_id,
            ref=f"{family_id}/{ref}",
            notes=json.dumps({"external_ref": ref}),
        )
        # event_media has no family_id column; both ids above belong to this family.
        conn.execute(
            "INSERT INTO event_media (event_id, media_item_id) VALUES (%s::uuid, %s)",
            (event["id"], media["id"]),
        )
        out[ref] = event["id"]
    conn.commit()
    return out


def _sessions(conn, family_id: str) -> list[dict]:
    """Every session row of one family."""
    return db.fetch_all(
        conn, "SELECT * FROM sessions WHERE family_id = %(family_id)s", family_id=family_id
    )


def test_writes_sessions_linked_to_the_ingested_events(test_db, tiny_family):
    """Attempts point at the family's real event ids, and the last session was yesterday."""
    with db.connect(test_db) as conn:
        events = _ingest(conn, "fam-tiny", ["m1", "m2"])
    summary = write_seed_sessions(*tiny_family, n_sessions=3, seed=1)
    assert summary.startswith("fam-tiny: 3 sessions")
    with db.connect(test_db) as conn:
        sessions = _sessions(conn, "fam-tiny")
        attempts = db.fetch_all(
            conn,
            "SELECT event_id::text AS e FROM recall_attempts WHERE family_id = %(family_id)s",
            family_id="fam-tiny",
        )
    assert len(sessions) == 3
    assert {s["kind"] for s in sessions} == {"baseline"}
    assert {s["stop_reason"] for s in sessions} == {STOP_REASON}
    assert attempts and {a["e"] for a in attempts} <= set(events.values())
    yesterday = dt.datetime.now(dt.UTC) - dt.timedelta(days=1)
    assert abs(max(s["started_at"] for s in sessions) - yesterday) < dt.timedelta(minutes=1)


def test_rerun_replaces_only_its_own_simulated_rows(test_db, tiny_family):
    """A second run swaps simulated sessions but keeps real ones and other families' rows."""
    with db.connect(test_db) as conn:
        _ingest(conn, "fam-tiny", ["m1", "m2"])
        _ingest(conn, "fam-other", ["m1"])
        for fam, reason in (("fam-tiny", "completed"), ("fam-other", STOP_REASON)):
            db.execute(
                conn,
                """INSERT INTO sessions (family_id, kind, stop_reason)
                   VALUES (%(family_id)s, 'baseline', %(r)s)""",
                family_id=fam,
                r=reason,
            )
    write_seed_sessions(*tiny_family, n_sessions=2, seed=1)
    write_seed_sessions(*tiny_family, n_sessions=2, seed=1)
    with db.connect(test_db) as conn:
        reasons = sorted(s["stop_reason"] for s in _sessions(conn, "fam-tiny"))
        other = _sessions(conn, "fam-other")
    assert reasons == ["completed", STOP_REASON, STOP_REASON]
    assert [s["stop_reason"] for s in other] == [STOP_REASON]


def test_skips_a_family_that_is_not_fully_ingested(test_db, tiny_family, capsys):
    """A family missing a memory in the graph gets no rows and a hint to run the pipeline."""
    with db.connect(test_db) as conn:
        _ingest(conn, "fam-tiny", ["m1"])
    assert write_seed_sessions(*tiny_family, n_sessions=2, seed=1) == (
        "no seed families in the database"
    )
    assert "skipping fam-tiny" in capsys.readouterr().out
    with db.connect(test_db) as conn:
        assert _sessions(conn, "fam-tiny") == []
