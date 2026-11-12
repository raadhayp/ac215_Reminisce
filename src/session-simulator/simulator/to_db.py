"""`make simulate-to-db`: simulated baseline sessions for the seed families, in local Postgres.

Gives the app's Session tab and the adaptive endpoint a recall history to work from. Times are
shifted so the last simulated session was yesterday. Only rows this tool wrote before
(sessions with stop_reason = 'simulated', and their attempts) are replaced; nothing else in
the database is touched. Every statement is scoped by family_id.
"""

import datetime as dt
from pathlib import Path

from reminisce_common import db
from reminisce_common.features import external_refs
from simulator.patient import load_patients
from simulator.policies import BaselinePolicy
from simulator.simulate import simulate

STOP_REASON = "simulated"


def write_seed_sessions(synthetic_dir: Path, truth_dir: Path, n_sessions: int, seed: int) -> str:
    """Simulate and insert sessions for every ingested seed family; returns a summary line."""
    patients = load_patients(synthetic_dir, truth_dir, generated=[])
    done = []
    with db.connect() as conn:
        for patient in patients:
            fam = patient.family_id
            event_of = {ref: eid for eid, ref in external_refs(conn, fam).items()}
            if not all(m.memory_id in event_of for m in patient.memories):
                print(f"skipping {fam}: not ingested yet (run `make run` first)")
                continue
            sessions, attempts = simulate(patient, BaselinePolicy(), n_sessions, seed)
            shift = _shift(sessions)
            db.execute(
                conn,
                "DELETE FROM sessions WHERE family_id = %(family_id)s AND stop_reason = %(r)s",
                family_id=fam,
                r=STOP_REASON,
            )
            ids = {}
            for s in sessions:
                row = db.execute(
                    conn,
                    """INSERT INTO sessions (family_id, kind, started_at, ended_at, stop_reason)
                       VALUES (%(family_id)s, 'baseline', %(t)s, %(t)s, %(r)s) RETURNING id""",
                    family_id=fam,
                    t=s["started_at"] + shift,
                    r=STOP_REASON,
                )
                ids[s["id"]] = row["id"]
            for a in attempts:
                db.execute(
                    conn,
                    """INSERT INTO recall_attempts (session_id, family_id, event_id, hint_level,
                           outcome, resonance, response_latency_ms, days_since_last_attempt,
                           created_at)
                       VALUES (%(sid)s, %(family_id)s, %(eid)s::uuid, %(hint)s, %(outcome)s,
                               %(res)s, %(lat)s, %(gap)s, %(t)s)""",
                    family_id=fam,
                    sid=ids[a["session_id"]],
                    eid=event_of[a["event_id"]],
                    hint=a["hint_level"],
                    outcome=a["outcome"],
                    res=a["resonance"],
                    lat=a["response_latency_ms"],
                    gap=a["days_since_last_attempt"],
                    t=a["created_at"] + shift,
                )
            conn.commit()
            done.append(f"{fam}: {len(sessions)} sessions, {len(attempts)} attempts")
    return "\n".join(done) or "no seed families in the database"


def _shift(sessions: list[dict]) -> dt.timedelta:
    """Offset that moves the last simulated session to yesterday."""
    last = max(s["started_at"] for s in sessions)
    return dt.datetime.now(dt.UTC) - dt.timedelta(days=1) - last
