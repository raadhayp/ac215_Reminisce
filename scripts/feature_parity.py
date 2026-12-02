"""Train/serve parity: recall-model features from dataset files vs. from the memory graph.

Training builds each memory's features from `family.json` (reminisce_common.features.
memory_infos_from_family); serving builds them from Postgres (memory_infos_from_graph). This
check ingests nothing: it reads the seed families from a running database (after `make run`)
and fails if any feature differs, except the known, documented cases below.

    uv run --project src/common --frozen python scripts/feature_parity.py
"""

import json
import sys
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from reminisce_common.envfile import read_env_files
from reminisce_common.features import (
    Attempt,
    build_features,
    external_refs,
    memory_infos_from_family,
    memory_infos_from_graph,
)

REPO = Path(__file__).resolve().parents[1]
SEED = REPO / "data" / "synthetic" / "families"
# The processor also links people named only inside the notes text (its LLM extraction step,
# replayed from the cache); the dataset builder sees only the structured people_mentioned list.
KNOWN = {
    ("fam-marsh", "h08"): "notes name Grandpa Walt; people_mentioned does not",
    ("fam-marsh", "h01"): "connectivity: shares Grandpa Walt with h08 (same cause)",
    ("fam-russo", "r07"): "notes name Nonno Vito; people_mentioned does not",
    ("fam-russo", "r01"): "connectivity: shares Nonno Vito with r07 (same cause)",
}


def main() -> int:
    """Compare every seed memory's features on both paths; exit 1 on an unexpected mismatch."""
    env = read_env_files(REPO)
    conninfo = (
        f"host=localhost port={env.get('POSTGRES_HOST_PORT', '5433')} "
        f"dbname={env['POSTGRES_DB']} user={env['POSTGRES_USER']} "
        f"password={env['POSTGRES_PASSWORD']}"
    )
    history = [Attempt("x", 1.0, 0, "unaided")]  # history features are path-independent
    bad, checked = [], 0
    with psycopg.connect(conninfo, row_factory=dict_row) as conn:
        for family_file in sorted(SEED.glob("*/family.json")):
            family = json.loads(family_file.read_text())
            fam = family["family_id"]
            from_files = {m.memory_id: m for m in memory_infos_from_family(family)}
            refs = external_refs(conn, fam)
            for graph in memory_infos_from_graph(conn, fam):
                key = refs.get(graph.memory_id)
                if key not in from_files:
                    bad.append(f"{fam}: graph event {graph.memory_id} has no dataset memory")
                    continue
                f1 = build_features(from_files[key], history, 10.0, 2026)
                f2 = build_features(graph, history, 10.0, 2026)
                diffs = sorted(k for k in f1 if f1[k] != f2[k])
                checked += 1
                if diffs and (fam, key) not in KNOWN:
                    bad.append(f"{fam}/{key}: {diffs}")
                elif diffs:
                    print(f"known difference {fam}/{key} {diffs}: {KNOWN[(fam, key)]}")
    for line in bad:
        print(f"MISMATCH {line}")
    print(f"{checked} memories compared, {len(bad)} unexpected mismatches")
    return 1 if bad or checked == 0 else 0


if __name__ == "__main__":
    sys.exit(main())
