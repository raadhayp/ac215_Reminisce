# /// script
# requires-python = ">=3.12"
# dependencies = ["psycopg[binary]==3.3.6"]
# ///
"""Reproducibility check (`make repro-check`): does re-ingesting give the same memories?

Ingests the seed set twice from scratch in mock mode, with the real containers, in a
separate compose project (its own database on its own port, so your `make run` data is never
touched). Then, for every memory event, keyed by family and memory key:

- the chunk text's sha256 must be identical in both runs;
- the embedding's cosine similarity to the first run must be >= 0.9999;
- the chunk text's sha256 must match the committed baseline (docs/examples/repro/chunk_hashes.json).

Writes docs/examples/repro/report.md and exits 1 on any drift. After an intended change
(e.g. a new chunk template), run with --update-baseline and commit the new baseline.
"""

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "examples" / "repro"
BASELINE = OUT / "chunk_hashes.json"
PROJECT = "reminisce-repro"
MIN_COSINE = 0.9999

QUERY = """
SELECT e.family_id,
       string_agg(DISTINCT m.family_notes->>'external_ref', '+'
                  ORDER BY m.family_notes->>'external_ref') AS memory_key,
       mc.chunk_text, mc.embedding::text AS embedding, mc.chunk_strategy_version
FROM memory_chunks mc
JOIN memory_events e ON e.id = mc.event_id
JOIN event_media em ON em.event_id = e.id
JOIN media_items m ON m.id = em.media_item_id
WHERE e.family_id LIKE 'fam-%'
GROUP BY e.family_id, mc.chunk_text, mc.embedding, mc.chunk_strategy_version
"""


def env_file_values() -> dict[str, str]:
    """.env.example defaults, overridden by .env (the same order docker compose uses)."""
    values = {}
    for name in (".env.example", ".env"):
        path = ROOT / name
        if path.exists():
            for line in path.read_text().splitlines():
                key, sep, value = line.partition("=")
                if sep and not line.lstrip().startswith("#") and value.strip():
                    values[key.strip()] = value.strip()
    return values


def compose(args: list[str], env: dict) -> None:
    """Run `docker compose -p reminisce-repro ...` from the repo root."""
    subprocess.run(["docker", "compose", "-p", PROJECT, *args], cwd=ROOT, env=env, check=True)  # noqa: S603, S607


def ingest_once(env: dict, conninfo: str) -> dict[str, dict]:
    """Fresh database, collector + processor batch, then read every seed chunk."""
    compose(["down", "-v", "--remove-orphans"], env)
    try:
        compose(["up", "--build", "-d", "--wait", "data-processor"], env)
        with psycopg.connect(conninfo) as conn:
            rows = conn.execute(QUERY).fetchall()
    finally:
        compose(["down", "-v", "--remove-orphans"], env)
    chunks = {}
    for family_id, memory_key, text, embedding, version in rows:
        chunks[f"{family_id}:{memory_key}"] = {
            "sha256": hashlib.sha256(text.encode()).hexdigest(),
            "embedding": json.loads(embedding),
            "version": version,
        }
    return chunks


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


def main() -> int:
    """Ingest twice, compare with each other and the baseline, write the report."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--update-baseline", action="store_true")
    parser.add_argument("--port", default=os.environ.get("REPRO_PG_PORT", "5434"))
    args = parser.parse_args()

    values = env_file_values()
    env = {
        **os.environ,
        "COMPOSE_PROJECT_NAME": PROJECT,
        "POSTGRES_HOST_PORT": args.port,
        "MOCK_MODELS": "true",
        "SYNTHETIC_SETS": "seed",
        "PROCESSOR_PORT": os.environ.get("REPRO_PROCESSOR_PORT", "8101"),
        "GIT_COMMIT": os.environ.get("GIT_COMMIT", "repro"),
    }
    conninfo = (
        f"host=localhost port={args.port} dbname={values['POSTGRES_DB']} "
        f"user={values['POSTGRES_USER']} password={values['POSTGRES_PASSWORD']}"
    )
    first, second = ingest_once(env, conninfo), ingest_once(env, conninfo)

    problems = []
    rows = []
    if set(first) != set(second):
        problems.append(f"different memories: {sorted(set(first) ^ set(second))}")
    baseline = json.loads(BASELINE.read_text())["chunks"] if BASELINE.exists() else {}
    OUT.mkdir(parents=True, exist_ok=True)
    if args.update_baseline or not baseline:
        versions = sorted({c["version"] for c in first.values()})
        BASELINE.write_text(
            json.dumps(
                {
                    "chunk_strategy_version": versions,
                    "embedding_model": values.get("EMBEDDING_MODEL"),
                    "chunks": {k: first[k]["sha256"] for k in sorted(first)},
                },
                indent=2,
            )
            + "\n"
        )
        print(f"baseline written: {BASELINE.relative_to(ROOT)}")
        baseline = {k: first[k]["sha256"] for k in first}
    for key in sorted(set(first) & set(second)):
        a, b = first[key], second[key]
        cos = cosine(a["embedding"], b["embedding"])
        same_text = a["sha256"] == b["sha256"]
        matches_baseline = baseline.get(key) == a["sha256"]
        rows.append((key, same_text, cos, matches_baseline))
        if not same_text:
            problems.append(f"{key}: chunk text differs between runs")
        if cos < MIN_COSINE:
            problems.append(f"{key}: embedding cosine {cos:.6f} < {MIN_COSINE}")
        if not matches_baseline:
            problems.append(f"{key}: chunk text differs from the committed baseline")
    if set(baseline) != set(first):
        problems.append(f"memories differ from the baseline: {sorted(set(baseline) ^ set(first))}")

    lines = [
        f"# Reproducibility check: {'PASSED' if not problems else 'FAILED'}",
        "",
        "The seed set was ingested twice from an empty database in mock mode. Each row is one",
        f"memory event. Embedding cosine must be at least {MIN_COSINE}; chunk text must match",
        "exactly, and must match the committed baseline (`chunk_hashes.json`).",
        "",
        f"Memories compared: {len(rows)}. Minimum cosine: "
        f"{min((r[2] for r in rows), default=0):.6f}.",
        "",
        "| Memory | Same chunk text | Embedding cosine | Matches baseline |",
        "|---|---|---|---|",
    ]
    lines += [
        f"| {k} | {'yes' if t else 'NO'} | {c:.6f} | {'yes' if m else 'NO'} |"
        for k, t, c, m in rows
    ]
    if problems:
        lines += ["", "## Problems", ""] + [f"- {p}" for p in problems]
    (OUT / "report.md").write_text("\n".join(lines) + "\n")
    print("\n".join(problems) or f"reproducible: {len(rows)} memories identical across runs")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
