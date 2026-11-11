"""How many duplicate candidates each lower edge would log, per family (seed + v2).

Used to choose DUPLICATE_CANDIDATE_MIN. Run it against a database ingested with a low edge
so every pair at or above 0.85 is logged:

    # in .env: DUPLICATE_CANDIDATE_MIN=0.85
    make clean && SYNTHETIC_SETS=seed,generated make run
    uv run --project src/data-processor python scripts/duplicate_candidate_report.py [--dataset v2]

Each logged pair is classified from the memory keys of its events and the v2 labels:
"same memory (missed link)" (both events hold uploads of one memory), "near-miss" (a labeled
near-miss pair), or "unrelated". A good edge rarely logs unrelated pairs.

It reads every family on purpose (an offline analysis of a local test database, not a service
query), which is why it does not go through the family-scoped db helpers.
"""

import argparse
import json
from collections import defaultdict
from pathlib import Path

import psycopg

from reminisce_common.envfile import read_env_files

ROOT = Path(__file__).resolve().parent.parent
EDGES = (0.88, 0.90, 0.92)


def connect() -> psycopg.Connection:
    """The local compose database, with credentials from .env.example / .env."""
    env = read_env_files(ROOT)
    return psycopg.connect(
        f"host=localhost port={env['POSTGRES_HOST_PORT']} dbname={env['POSTGRES_DB']} "
        f"user={env['POSTGRES_USER']} password={env['POSTGRES_PASSWORD']}"
    )


def memory_keys(conn: psycopg.Connection) -> dict[str, set[str]]:
    """event id -> memory keys of the uploads attached to it."""
    keys = defaultdict(set)
    for event, ref in conn.execute(
        """SELECT em.event_id::text, m.family_notes->>'external_ref'
           FROM event_media em JOIN media_items m ON m.id = em.media_item_id"""
    ):
        if ref:
            keys[event].add(ref)
    return keys


def classify(conn: psycopg.Connection, near: set) -> dict[str, list[tuple[float, str]]]:
    """family -> [(similarity, kind)] for every logged candidate pair."""
    keys = memory_keys(conn)
    by_family = defaultdict(list)
    for family, a, b, similarity in conn.execute(
        "SELECT family_id, event_a::text, event_b::text, similarity FROM duplicate_candidates"
    ):
        ka, kb = keys[a], keys[b]
        if ka & kb:
            kind = "same memory (missed link)"
        elif any((family, frozenset((x, y))) in near for x in ka for y in kb):
            kind = "near-miss"
        else:
            kind = "unrelated"
        by_family[family].append((similarity, kind))
    return by_family


def report_edge(edge: float, groups: dict[str, list[str]], by_family: dict) -> None:
    """Print, per group of families, how many pairs this edge would log and of which kind."""
    print(f"\nedge {edge:.2f}")
    for group, families in groups.items():
        per_family = [sum(1 for s, _ in by_family[f] if s >= edge) for f in families]
        kinds = defaultdict(int)
        for f in families:
            for s, kind in by_family[f]:
                if s >= edge:
                    kinds[kind] += 1
        with_any = sum(1 for n in per_family if n)
        print(
            f"  {group:4s}: {sum(per_family):3d} pairs, {with_any}/{len(families)} families "
            f"with any, max {max(per_family, default=0)} per family; {dict(kinds)}"
        )


def okafor_check(conn: psycopg.Connection) -> None:
    """The seed set's 1992/1993 citizenship uploads must still be one event with a conflict."""
    events = conn.execute(
        """SELECT count(DISTINCT em.event_id) FROM event_media em JOIN media_items m
           ON m.id = em.media_item_id WHERE m.family_id = 'fam-okafor'
           AND m.family_notes->>'external_ref' = 'o05'"""
    ).fetchone()[0]
    dates = conn.execute(
        """SELECT array_agg(value ORDER BY value) FROM facts WHERE family_id = 'fam-okafor'
           AND field = 'date' AND conflict_group IS NOT NULL"""
    ).fetchone()[0]
    print(f"\nfam-okafor o05 citizenship: {events} event(s); conflicting dates flagged: {dates}")


def main() -> None:
    """Print candidate counts per edge for the seed set and one generated dataset."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dataset", default="v2", help="generated dataset name (default v2)")
    args = parser.parse_args()
    labels_file = ROOT / "data" / "synthetic" / "generated" / args.dataset / "labels.json"
    labels = json.loads(labels_file.read_text())
    near = {(n["family_id"], frozenset(n["memory_keys"])) for n in labels["near_miss_pairs"]}
    with connect() as conn:
        by_family = classify(conn, near)
        families = sorted(f for (f,) in conn.execute("SELECT id FROM families"))
        groups = {
            "seed": [f for f in families if f.startswith("fam-")],
            args.dataset: [f for f in families if f.startswith(f"gen-{args.dataset}-")],
        }
        logged = sum(len(v) for v in by_family.values())
        print(f"logged: {logged} pairs in {len(by_family)} of {len(families)} families")
        for edge in EDGES:
            report_edge(edge, groups, by_family)
        okafor_check(conn)


if __name__ == "__main__":
    main()
