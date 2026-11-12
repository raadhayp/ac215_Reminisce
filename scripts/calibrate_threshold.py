"""Measure the event-match threshold on labeled pairs from a generated dataset.

    make calibrate DATASET=v2
    (= uv run --project src/data-processor python scripts/calibrate_threshold.py --dataset ...)

Runs in the data-processor's environment and uses the processor's own code: mock (or
recorded) transcription, scene description and extraction, provenance, entity resolution,
the chunk template and the EMBEDDING_MODEL embeddings. For each pair it builds both uploads' draft
chunks the way `process_upload` does, then asks `link.choose_event` whether the second would
be merged into the first at each threshold.

Pairs, from the dataset's labels.json:
- same-event pairs (two relatives, one memory): should merge;
- near-miss pairs (two memories, same people and place, 1-2 years apart): must not merge;
- every other pair of memories in the same family: must not merge.

Writes a table of precision and recall for thresholds 0.85-0.99, and a recommendation, to
docs/examples/threshold_calibration.md. It never changes EVENT_MATCH_THRESHOLD: that is a
decision for the team.
"""

import argparse
import json
import os
import sys
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src" / "data-processor"))


def configure_env() -> None:
    """Settings for running the processor's code on the host, in mock mode.

    Shell variables win, then .env, then .env.example (the same layering as docker compose).
    """
    from reminisce_common.envfile import read_env_files

    for key, value in read_env_files(ROOT).items():
        os.environ.setdefault(key, value)
    os.environ["MOCK_MODELS"] = "true"
    os.environ["CACHE_DIR"] = str(ROOT / "data" / "cache")
    os.environ["POSTGRES_HOST"] = "unused"  # no database is touched


configure_env()

from reminisce_common.dates import date_precision, life_period, year_of  # noqa: E402
from reminisce_common.embeddings import embed  # noqa: E402
from reminisce_common.schemas import FamilyNotes  # noqa: E402
from steps import chunk, describe, extract, link, resolve, transcribe  # noqa: E402

THRESHOLDS = [round(0.85 + 0.01 * i, 2) for i in range(15)]


def draft(family: dict, family_dir: Path, memory_key: str, upload: dict) -> dict:
    """The draft chunk, resolved people and date for one upload, as process_upload builds them."""
    people = [
        resolve.Candidate(
            id=p["name"],
            canonical_name=p["name"],
            aliases=tuple(p.get("aliases", [])),
            relationship=p["relationship"],
        )
        for p in family["people"]
    ]
    notes = FamilyNotes(
        uploader_name=upload["uploader"],
        notes=upload["notes"],
        caption=upload["caption"],
        approx_date=upload.get("approx_date"),
        place=upload.get("place"),
        people_mentioned=upload["people_mentioned"],
        emotional_weight=upload["emotional_weight"],
        external_ref=memory_key,
    )
    transcript = None
    if upload.get("voice_note"):
        transcript, _ = transcribe.run(family_dir / upload["voice_note"]["file"], "generated")
    scene = describe.run(family_dir / upload["photo"]["file"], "generated")
    extracted = extract.run(notes, transcript, scene, "generated")
    facts = extract.assign_provenance(extracted, notes, transcript, scene)
    person_ids, kept = [], []
    for fact in facts:
        if fact.field != "person":
            kept.append(fact)
            continue
        pid = resolve.resolve(fact.value, people).person_id
        if pid and pid not in person_ids:
            person_ids.append(pid)
            kept.append(fact.model_copy(update={"value": pid}))
    verified_date = next((f.value for f in kept if f.field == "date" and f.verified), None)
    approx_date = verified_date or (extracted.approx_date.value if extracted.approx_date else None)
    place = next((f.value for f in kept if f.field == "place" and f.verified), None) or (
        extracted.place.value if extracted.place else None
    )
    birth = next(p["birth_year"] for p in family["people"] if p["is_focal"])
    text = chunk.build_chunk_text(
        chunk.ChunkInput(
            title=extracted.title,
            summary=extracted.summary,
            place=place,
            life_period=life_period(approx_date, birth),
            people=[f.value for f in kept if f.field == "person"],
            facts=[chunk.ChunkFact(f.field, f.value, f.verified) for f in kept],
            scenes=[describe.scene_text(scene)],
        )
    )
    return {"text": text, "people": set(person_ids), "date": approx_date}


def pairs(dataset: Path) -> list[dict]:
    """Every labeled pair (and every other same-family memory pair) with its two drafts."""
    labels = json.loads((dataset / "labels.json").read_text())
    near = {(n["family_id"], frozenset(n["memory_keys"])) for n in labels["near_miss_pairs"]}
    same = {(s["family_id"], s["memory_key"]) for s in labels["same_event_pairs"]}
    out = []
    for family_file in sorted((dataset / "families").glob("*/family.json")):
        family = json.loads(family_file.read_text())
        fid, base = family["family_id"], family_file.parent
        memories = family["memories"]
        for memory in memories:
            if (fid, memory["memory_key"]) in same and len(memory["uploads"]) >= 2:
                a, b = memory["uploads"][:2]
                out.append(
                    {
                        "kind": "same_event",
                        "family": fid,
                        "keys": memory["memory_key"],
                        "a": draft(family, base, memory["memory_key"], a),
                        "b": draft(family, base, memory["memory_key"], b),
                    }
                )
        for m1, m2 in combinations(memories, 2):
            kind = (
                "near_miss"
                if (fid, frozenset((m1["memory_key"], m2["memory_key"]))) in near
                else "other"
            )
            out.append(
                {
                    "kind": kind,
                    "family": fid,
                    "keys": f"{m1['memory_key']}/{m2['memory_key']}",
                    "a": draft(family, base, m1["memory_key"], m1["uploads"][0]),
                    "b": draft(family, base, m2["memory_key"], m2["uploads"][0]),
                }
            )
    texts = [t for p in out for t in (p["a"]["text"], p["b"]["text"])]
    vectors = embed(texts)
    for i, p in enumerate(out):
        va, vb = vectors[2 * i], vectors[2 * i + 1]
        p["similarity"] = sum(x * y for x, y in zip(va, vb, strict=True))
    return out


def merged(pair: dict, threshold: float) -> bool:
    """Would the processor link upload b into the event made from upload a?"""
    candidate = link.EventCandidate(
        event_id="a",
        similarity=pair["similarity"],
        approx_date=pair["a"]["date"],
        person_ids=frozenset(pair["a"]["people"]),
    )
    return (
        link.choose_event([candidate], pair["b"]["people"], pair["b"]["date"], threshold)
        is not None
    )


def date_rule_whatif(found: list[dict], threshold: float) -> list[str]:
    """Markdown rows: the same pairs and similarities under stricter date rules.

    Each rule applies only when both dates are a year or finer; decades and missing dates keep
    the 2-year tolerance. The middle row is the processor's rule (steps/link.py).
    """
    from reminisce_common.dates import year_of

    def allows(a: str | None, b: str | None, tolerance: int) -> bool:
        """Whether two dates pass a date rule with this tolerance."""
        ya, yb = year_of(a), year_of(b)
        if ya is None or yb is None:
            return True
        precise = all(date_precision(d) in ("year", "month", "day") for d in (a, b))
        return abs(ya - yb) <= (tolerance if precise else link.VAGUE_DATE_TOLERANCE_YEARS)

    def merges(p: dict, tolerance: int) -> bool:
        """Whether the pair would merge at the threshold under this rule."""
        return bool(
            p["similarity"] >= threshold
            and p["a"]["people"] & p["b"]["people"]
            and allows(p["a"]["date"], p["b"]["date"], tolerance)
        )

    rows = []
    for name, tolerance in (
        ("years within 2 (before M3)", 2),
        ("within 1 if precise (current)", 1),
        ("same year if precise", 0),
    ):
        counts = {
            k: sum(merges(p, tolerance) for p in found if p["kind"] == k)
            for k in ("same_event", "near_miss", "other")
        }
        total = {k: sum(p["kind"] == k for p in found) for k in counts}
        rows.append(
            f"| {name} | {counts['same_event']} / {total['same_event']} | "
            f"{counts['near_miss']} / {total['near_miss']} | {counts['other']} |"
        )
    return rows


def interpretation(pos: list[float], near: list[float], found: list[dict], current: float):
    """The plain-language reading of the numbers above (markdown bullets)."""
    near_gaps = sorted(
        {
            abs(year_of(p["a"]["date"]) - year_of(p["b"]["date"]))
            for p in found
            if p["kind"] == "near_miss" and year_of(p["a"]["date"]) and year_of(p["b"]["date"])
        }
    )
    candidate_min = float(os.environ.get("DUPLICATE_CANDIDATE_MIN", "0.92"))
    return [
        f"- **Similarity alone cannot separate the two groups.** Same-event pairs score "
        f"{pos[0]:.3f}-{pos[-1]:.3f} and near-miss pairs {near[0]:.3f}-{near[-1]:.3f}: the ranges "
        "overlap, so any threshold either misses duplicates or merges near-misses.",
        "- **A false merge is worse than a missed one.** A wrong merge mixes two memories' "
        "facts into one event (and can raise conflicts between facts that never disagreed); a "
        "missed link only leaves two events that a family can join later. So the threshold "
        f"stays at {current:.2f}, where ordinary pairs never merge, and dates do the separating.",
        "- **The date-rule gain is partly by construction.** Generated near-miss pairs are "
        + (
            f"all exactly {near_gaps[0]} years apart"
            if len(near_gaps) == 1
            else f"{', '.join(map(str, near_gaps))} years apart"
        )
        + " (the planner tries 2 years first), so "
        "a 1-year rule blocks them by design. Real near-misses one year apart (consecutive "
        "summers) would still pass it.",
        f"- **Borderline pairs are logged, not acted on.** Unlinked pairs at or above "
        f"{candidate_min:.2f} that share a person, and the same photo with dates too far apart, "
        "go to `duplicate_candidates`. Family decisions on them (same / different / unsure) "
        "become labeled data to recalibrate linking on real families. The edge was chosen "
        "from candidate counts per family, in "
        "[docs/architecture.md](../architecture.md#borderline-pairs-logged-not-acted-on).",
        "- **M4 plan: three bands,** switched on once the review UI exists: auto-link when "
        "certain, ask the family in the middle band, keep separate below it. A link never "
        "overwrites facts and can be undone.",
    ]


def table(found: list[dict]) -> list[dict]:
    """Merges, false merges, precision and recall at every threshold."""
    rows = []
    for t in THRESHOLDS:
        tp = sum(merged(p, t) for p in found if p["kind"] == "same_event")
        fn = sum(not merged(p, t) for p in found if p["kind"] == "same_event")
        fp_near = sum(merged(p, t) for p in found if p["kind"] == "near_miss")
        fp_other = sum(merged(p, t) for p in found if p["kind"] == "other")
        fp = fp_near + fp_other
        rows.append(
            {
                "threshold": t,
                "tp": tp,
                "fn": fn,
                "fp_near_miss": fp_near,
                "fp_other": fp_other,
                "precision": tp / (tp + fp) if tp + fp else 1.0,
                "recall": tp / (tp + fn) if tp + fn else 0.0,
            }
        )
    return rows


def recommend(rows: list[dict]) -> str:
    """The threshold with no false merge and the highest recall (at least 0.5; lowest on ties);
    if none, say so and give the best-F1 threshold."""
    safe = [r for r in rows if r["fp_near_miss"] + r["fp_other"] == 0 and r["recall"] >= 0.5]
    if safe:
        best = max(safe, key=lambda r: (r["recall"], -r["threshold"]))
        return (
            f"The lowest threshold with no false merge and the highest recall is "
            f"**{best['threshold']:.2f}** (recall {best['recall']:.2f})."
        )

    def f1(r):
        p, rec = r["precision"], r["recall"]
        return 2 * p * rec / (p + rec) if p + rec else 0.0

    best = max(rows, key=lambda r: (f1(r), r["threshold"]))
    return (
        "**No usable threshold separates the pairs**: every threshold that merges at least half "
        "of the same-event pairs also merges a pair that must stay apart. The best balance (F1 "
        f"{f1(best):.2f}) is at **{best['threshold']:.2f}**: {best['tp']} of "
        f"{best['tp'] + best['fn']} same-event pairs merged, {best['fp_near_miss']} near-miss "
        f"and {best['fp_other']} other false merges. Similarity alone cannot tell a near-miss "
        "from the same event when the text is this alike; the date rule does the separating "
        "(see the table above)."
    )


def main() -> int:
    """Build every pair, score it, and write the calibration report."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dataset", type=Path, default=ROOT / "data/synthetic/generated/v2")
    parser.add_argument("--out", type=Path, default=ROOT / "docs/examples/threshold_calibration.md")
    args = parser.parse_args()
    if not (args.dataset / "labels.json").exists():
        print(f"no dataset at {args.dataset}; run `make synth` first", file=sys.stderr)
        return 1
    found = pairs(args.dataset)
    rows = table(found)
    current = float(os.environ.get("EVENT_MATCH_THRESHOLD", "0.94"))

    def scores(kind):
        return sorted(p["similarity"] for p in found if p["kind"] == kind)

    pos, near, other = scores("same_event"), scores("near_miss"), scores("other")
    report = (
        json.loads((args.dataset / "report.json").read_text())
        if (args.dataset / "report.json").exists()
        else {}
    )
    lines = [
        "# Event-match threshold calibration",
        "",
        f"Dataset `{args.dataset.name}` (writer: {report.get('writer', '?')}), "
        f"{len(pos)} same-event pairs (should merge), {len(near)} near-miss pairs and "
        f"{len(other)} other same-family pairs (must not merge). Each pair's draft chunks are "
        "built with the processor's own steps. A pair merges when `link.choose_event` accepts "
        "it: similarity at or above the threshold, a shared person, and compatible dates "
        "(within 1 year when both dates are a year or finer, else within 2).",
        "",
        "| Similarity | min | median | max |",
        "|---|---|---|---|",
    ]
    for name, values in (("same-event", pos), ("near-miss", near), ("other pairs", other)):
        if values:
            lines.append(
                f"| {name} | {values[0]:.3f} | {values[len(values) // 2]:.3f} | {values[-1]:.3f} |"
            )
    lines += [
        "",
        "| Threshold | Same-event merged | False merges: near-miss | False merges: other "
        "| Precision | Recall |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        mark = " (current)" if abs(r["threshold"] - current) < 1e-9 else ""
        lines.append(
            f"| {r['threshold']:.2f}{mark} | {r['tp']} / {r['tp'] + r['fn']} "
            f"| {r['fp_near_miss']} | {r['fp_other']} | {r['precision']:.2f} | {r['recall']:.2f} |"
        )
    lines += [
        "",
        f"## Date rules compared (at {current:.2f})",
        "",
        "| Date rule | Same-event merged | Near-miss false merges | Other false merges |",
        "|---|---|---|---|",
        *date_rule_whatif(found, current),
        "",
        "## What this means",
        "",
        *interpretation(pos, near, found, current),
        "",
        "## Recommendation",
        "",
        recommend(rows) + f" Current setting: {current:.2f}.",
        "",
        "This report does not change `EVENT_MATCH_THRESHOLD`. The processor steps run in mock "
        "mode here: extraction is built from the family's notes and the scene line is a stub, "
        "so a real-model processor run would give somewhat different chunk text."
        + (
            " The dataset's text comes from the template writer, which makes pairs look more "
            "alike than real text does."
            if report.get("writer") == "template"
            else ""
        ),
        "",
    ]
    args.out.write_text("\n".join(lines))
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
