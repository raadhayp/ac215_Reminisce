# /// script
# requires-python = ">=3.12"
# dependencies = ["psycopg[binary]==3.3.6"]
# ///
"""Export one processed synthetic upload (photo + voice note) as evidence (`make export-sample`).

Writes docs/examples/sample_ingestion/:
  input.json              what the family supplied (notes + structured fields, file names)
  transcript.json         whisper verbose_json + computed voice features
  scene_description.json  the vision model's scene-only description (unverified)
  memory_event.json       the resulting event, its people and linked media
  facts.json              every fact with source, verified flag and conflict group
  chunk.txt               the exact text that was embedded for retrieval
and a short log sample to docs/examples/logs/.

Reads Postgres directly through the compose port (POSTGRES_HOST_PORT, default 5433).
"""

import json
import os
import re
import sys
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "examples" / "sample_ingestion"
LOG_OUT = ROOT / "docs" / "examples" / "logs"
FAMILY, MEMORY_KEY = "fam-okafor", "o05"  # the citizenship memory: voice note + a conflict
SECRET = re.compile(r"(key|token|password|secret)", re.IGNORECASE)


def env() -> dict:
    """Settings from .env (shell variables win)."""
    values = {}
    for name in (".env.example", ".env"):
        path = ROOT / name
        if path.exists():
            for line in path.read_text().splitlines():
                if "=" in line and not line.lstrip().startswith("#"):
                    k, v = line.split("=", 1)
                    values[k.strip()] = v.strip()
    return {**values, **{k: v for k, v in os.environ.items() if v}}


def dump(name: str, payload) -> None:
    (OUT / name).write_text(json.dumps(payload, indent=2, default=str, sort_keys=True) + "\n")


def export_logs() -> None:
    """Copy the first lines of each service log, dropping any field that looks secret."""
    LOG_OUT.mkdir(parents=True, exist_ok=True)
    for log in sorted((ROOT / "logs").glob("*.jsonl")):
        lines = []
        for raw in log.read_text().splitlines()[:60]:
            record = json.loads(raw)
            lines.append(
                json.dumps(
                    {k: ("[redacted]" if SECRET.search(k) else v) for k, v in record.items()}
                )
            )
        (LOG_OUT / log.name).write_text("\n".join(lines) + "\n")


def main() -> int:
    """Export the sample and the log excerpt."""
    cfg = env()
    conninfo = (
        f"host=localhost port={cfg.get('POSTGRES_HOST_PORT', '5433')} "
        f"dbname={cfg['POSTGRES_DB']} user={cfg['POSTGRES_USER']} "
        f"password={cfg['POSTGRES_PASSWORD']}"
    )
    try:
        conn = psycopg.connect(conninfo, row_factory=dict_row, connect_timeout=5)
    except psycopg.OperationalError as exc:
        print(f"Postgres not reachable ({exc}). Run `make run` first.", file=sys.stderr)
        return 1
    with conn:
        photo = conn.execute(
            """SELECT * FROM media_items WHERE family_id = %s AND kind = 'photo'
               AND family_notes->>'external_ref' = %s ORDER BY created_at LIMIT 1""",
            (FAMILY, MEMORY_KEY),
        ).fetchone()
        if photo is None:
            print("Sample upload not found; has the processor finished?", file=sys.stderr)
            return 1
        audio = conn.execute(
            "SELECT * FROM media_items WHERE parent_media_id = %s", (photo["id"],)
        ).fetchone()
        transcript = conn.execute(
            "SELECT * FROM transcripts WHERE media_item_id = %s", (audio["id"],)
        ).fetchone()
        scene = conn.execute(
            "SELECT * FROM scene_descriptions WHERE media_item_id = %s", (photo["id"],)
        ).fetchone()
        event_id = conn.execute(
            "SELECT event_id FROM event_media WHERE media_item_id = %s", (photo["id"],)
        ).fetchone()["event_id"]
        event = conn.execute(
            "SELECT * FROM memory_events WHERE id = %s AND family_id = %s", (event_id, FAMILY)
        ).fetchone()
        people = conn.execute(
            """SELECT p.canonical_name, p.aliases, p.needs_confirmation FROM event_people ep
               JOIN people p ON p.id = ep.person_id WHERE ep.event_id = %s ORDER BY 1""",
            (event_id,),
        ).fetchall()
        media = conn.execute(
            """SELECT m.kind, m.source, m.family_notes->>'uploader_name' AS uploader,
                      m.family_notes->>'approx_date' AS date_supplied
               FROM event_media em JOIN media_items m ON m.id = em.media_item_id
               WHERE em.event_id = %s ORDER BY m.created_at""",
            (event_id,),
        ).fetchall()
        facts = conn.execute(
            """SELECT f.field, f.value, f.source, f.verified, f.conflict_group,
                      p.canonical_name AS supplied_by
               FROM facts f LEFT JOIN people p ON p.id = f.source_person_id
               WHERE f.event_id = %s AND f.family_id = %s
               ORDER BY f.verified DESC, f.field, f.value""",
            (event_id, FAMILY),
        ).fetchall()
        chunk = conn.execute(
            "SELECT chunk_text, embedding_model, chunk_strategy_version FROM memory_chunks "
            "WHERE event_id = %s AND family_id = %s",
            (event_id, FAMILY),
        ).fetchone()
        run = conn.execute(
            "SELECT data_version, git_commit, models FROM pipeline_runs WHERE id = %s",
            (event["pipeline_run_id"],),
        ).fetchone()

    OUT.mkdir(parents=True, exist_ok=True)
    dump(
        "input.json",
        {
            "family_id": FAMILY,
            "photo_file": Path(photo["uri"]).name,
            "voice_note_file": Path(audio["uri"]).name,
            "family_notes": photo["family_notes"],
        },
    )
    features = {
        k: transcript[k]
        for k in (
            "duration_s",
            "speech_rate_wpm",
            "pause_count",
            "mean_pause_ms",
            "max_pause_ms",
            "avg_logprob",
            "low_confidence",
        )
    }
    dump(
        "transcript.json",
        {
            "model": transcript["model"],
            "text": transcript["text"],
            "voice_features": features,
            "raw_verbose_json": transcript["raw_json"],
        },
    )
    dump(
        "scene_description.json",
        {
            k: scene[k]
            for k in (
                "model",
                "setting",
                "activities",
                "objects",
                "num_people",
                "approx_era",
                "mood",
            )
        },
    )
    dump(
        "memory_event.json",
        {
            "event": {
                k: event[k]
                for k in (
                    "id",
                    "title",
                    "summary",
                    "approx_date",
                    "date_precision",
                    "place",
                    "life_period",
                    "emotional_weight",
                )
            },
            "people": people,
            "linked_media": media,
            "pipeline_run": run,
        },
    )
    dump("facts.json", facts)
    (OUT / "chunk.txt").write_text(
        f"# embedding_model={chunk['embedding_model']} "
        f"chunk_strategy_version={chunk['chunk_strategy_version']}\n{chunk['chunk_text']}\n"
    )
    export_logs()
    print(
        f"exported {FAMILY}/{MEMORY_KEY} to {OUT.relative_to(ROOT)} and logs to "
        f"{LOG_OUT.relative_to(ROOT)}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
