"""How many duplicate candidates each lower edge would log, per family (seed + v2).

Used to choose DUPLICATE_CANDIDATE_MIN. Run it against a database ingested with a low edge
so every pair at or above 0.85 is logged:

    # in .env: DUPLICATE_CANDIDATE_MIN=0.85
    make clean && SYNTHETIC_SETS=seed,generated make run
    uv run --project src/data-processor python scripts/duplicate_candidate_report.py

Each logged pair is classified from the memory keys of its events and the v2 labels:
"same memory (missed link)" (both events hold uploads of one memory), "near-miss" (a labeled
near-miss pair), or "unrelated". A good edge rarely logs unrelated pairs.
"""

import json
from collections import defaultdict
from pathlib import Path

import psycopg

env = {}
for name in (".env.example", ".env"):
    for line in Path(name).read_text().splitlines():
        k, sep, v = line.partition("=")
        if sep and not line.startswith("#") and v.strip():
            env[k.strip()] = v.split("#")[0].strip()
conn = psycopg.connect(
    f"host=localhost port={env['POSTGRES_HOST_PORT']} dbname={env['POSTGRES_DB']} "
    f"user={env['POSTGRES_USER']} password={env['POSTGRES_PASSWORD']}"
)
keys = defaultdict(set)  # event -> memory keys of its media
for event, ref in conn.execute(
    """SELECT em.event_id::text, m.family_notes->>'external_ref'
       FROM event_media em JOIN media_items m ON m.id = em.media_item_id"""
):
    if ref:
        keys[event].add(ref)
labels = json.loads(Path("data/synthetic/generated/v2/labels.json").read_text())
near = {(n["family_id"], frozenset(n["memory_keys"])) for n in labels["near_miss_pairs"]}

rows = conn.execute(
    """SELECT family_id, event_a::text, event_b::text, similarity, signals
       FROM duplicate_candidates"""
).fetchall()
by = defaultdict(list)
for fam, a, b, sim, sig in rows:
    ka, kb = keys[a], keys[b]
    if ka & kb:
        kind = "same memory (missed link)"
    elif any((fam, frozenset((x, y))) in near for x in ka for y in kb):
        kind = "near-miss"
    else:
        kind = "unrelated"
    by[fam].append((sim, kind, sig.get("same_photo")))

families = sorted({f for (f,) in conn.execute("SELECT id FROM families")})
seed = [f for f in families if f.startswith("fam-")]
gen = [f for f in families if f.startswith("gen-v2-")]
print(f"logged at >= 0.85: {len(rows)} pairs in {len(by)} of {len(families)} families")
for edge in (0.88, 0.90, 0.92):
    print(f"\nedge {edge:.2f}")
    for group, fams in (("seed", seed), ("v2", gen)):
        per = [sum(1 for s, _, _ in by[f] if s >= edge) for f in fams]
        kinds = defaultdict(int)
        for f in fams:
            for s, k, _ in by[f]:
                if s >= edge:
                    kinds[k] += 1
        with_any = sum(1 for n in per if n)
        print(
            f"  {group:4s}: {sum(per):3d} pairs, {with_any}/{len(fams)} families with any, "
            f"max {max(per) if per else 0} per family; {dict(kinds)}"
        )

ok = conn.execute(
    """SELECT count(DISTINCT em.event_id) FROM event_media em JOIN media_items m
       ON m.id = em.media_item_id WHERE m.family_id = 'fam-okafor'
       AND m.family_notes->>'external_ref' = 'o05'"""
).fetchone()[0]
conflict = conn.execute(
    """SELECT array_agg(value ORDER BY value) FROM facts WHERE family_id = 'fam-okafor'
       AND field = 'date' AND conflict_group IS NOT NULL"""
).fetchone()[0]
print(f"\nfam-okafor o05 citizenship: {ok} event(s); conflicting dates flagged: {conflict}")
