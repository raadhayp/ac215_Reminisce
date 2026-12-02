"""Synthetic vs real descriptions: aggregate text statistics, nothing personal.

    python -m generator.compare_real --real data/raw/real \
        --dataset data/synthetic/generated/v2 data/synthetic/generated/v3 \
        --out docs/examples/synthetic_vs_real.md

Reads the pilot manifests (data/raw/real/pilot-*/manifest.yaml, DVC only, never in git) and a
generated dataset, and writes one markdown table of aggregates per group: the pilot items,
the whole synthetic dataset, each writer and each persona trait value. No text, name or
per-person value from the real data is written; groups smaller than MIN_GROUP are not shown.

Metrics per non-sparse description (notes): words; facts = the structured fields given with
it (date, place, each person mentioned); facts per 100 words; people per memory;
standardized type-token ratio (checks.style_metrics); and the share of notes in first
person (I / we / my / our).
"""

import argparse
import json
import statistics
from pathlib import Path

import yaml

from generator.checks import style_metrics, words
from generator.specs import Labels, Plan
from reminisce_common.family_data import RealManifest

MIN_GROUP = 10  # never show a group this small (privacy, and the numbers mean little)
FIRST_PERSON = {"i", "we", "my", "our", "me", "us"}


def item_row(notes: str, approx_date, place, people: list[str]) -> dict:
    """The statistics of one description."""
    n_words = len(words(notes))
    facts = bool(approx_date) + bool(place) + len(people)
    return {
        "notes": notes,
        "words": n_words,
        "facts": facts,
        "people": len(people),
        "first_person": bool(FIRST_PERSON & set(words(notes))),
    }


def real_rows(real_dir: Path) -> list[dict]:
    """One row per pilot item."""
    rows = []
    for path in sorted(real_dir.glob("pilot-*/manifest.yaml")):
        manifest = RealManifest.model_validate(yaml.safe_load(path.read_text()))
        for item in manifest.items:
            rows.append(item_row(item.notes, item.approx_date, item.place, item.people_mentioned))
    return rows


def synthetic_rows(dataset: Path) -> list[tuple[dict, dict]]:
    """(row, groups) per non-sparse upload; groups name its writer and persona traits."""
    plan = Plan.model_validate_json((dataset / "specs.json").read_text())
    labels = Labels.model_validate_json((dataset / "labels.json").read_text())
    sparse = {(s.family_id, s.memory_key, s.upload) for s in labels.sparse_items}
    specs = {f.family_id: f for f in plan.families}
    log = json.loads((dataset / "write_log.json").read_text())
    default_writer = log.get("model") or log["writer"]  # datasets before v3 have one writer
    out = []
    for path in sorted((dataset / "families").glob("*/family.json")):
        family = json.loads(path.read_text())
        fid = family["family_id"]
        writer = (family.get("generator") or {}).get("writer", default_writer)
        for memory in family["memories"]:
            for i, up in enumerate(memory["uploads"]):
                if (fid, memory["memory_key"], i) in sparse:
                    continue
                row = item_row(
                    up["notes"], up.get("approx_date"), up.get("place"), up["people_mentioned"]
                )
                groups = {"writer": writer, **specs[fid].personas.get(up["uploader"], {})}
                out.append((row, groups))
    return out


def summarize(rows: list[dict]) -> dict:
    """Aggregates over a group of rows."""
    n_words = [r["words"] for r in rows]
    style = style_metrics([r["notes"] for r in rows])
    return {
        "n": len(rows),
        "mean_words": round(statistics.mean(n_words), 1),
        "median_words": statistics.median(n_words),
        "length_cv": style["length_cv"],
        "facts_per_item": round(statistics.mean(r["facts"] for r in rows), 2),
        "facts_per_100_words": round(100 * sum(r["facts"] for r in rows) / max(1, sum(n_words)), 2),
        "people_per_item": round(statistics.mean(r["people"] for r in rows), 2),
        "first_person_share": round(statistics.mean(r["first_person"] for r in rows), 2),
        "sttr": style["sttr"],
    }


def compare(real_dir: Path, datasets: list[Path]) -> list[tuple[str, str, dict]]:
    """(group, value, aggregates) rows: real, then per dataset overall, by writer, by persona."""
    real = real_rows(real_dir)
    table = []
    if len(real) >= MIN_GROUP:
        table.append(("real", "pilot descriptions", summarize(real)))
    for dataset in datasets:
        synth = synthetic_rows(dataset)
        table.append(("synthetic", dataset.name, summarize([r for r, _ in synth])))
        axes = sorted({axis for _, g in synth for axis in g}, key=lambda a: (a != "writer", a))
        for axis in axes:
            for value in sorted({g[axis] for _, g in synth if axis in g}):
                rows = [r for r, g in synth if g.get(axis) == value]
                if len(rows) >= MIN_GROUP:
                    table.append((f"{dataset.name} {axis}", value, summarize(rows)))
    return table


COLUMNS = (
    ("n", "items"),
    ("mean_words", "mean words"),
    ("median_words", "median words"),
    ("length_cv", "length CV"),
    ("facts_per_item", "facts / item"),
    ("facts_per_100_words", "facts / 100 words"),
    ("people_per_item", "people / item"),
    ("first_person_share", "first person"),
    ("sttr", "STTR"),
)


def render(table: list[tuple[str, str, dict]]) -> str:
    """The markdown page: a short header and the table."""
    writers = sorted({v for g, v, _ in table if g.endswith(" writer")})
    lines = [
        "# Synthetic vs real descriptions",
        "",
        "Generated by `python -m generator.compare_real` (do not edit by hand). Aggregates "
        f"only; groups under {MIN_GROUP} items are not shown. Sparse (labeled short, undated or "
        "nameless) synthetic notes are excluded. Synthetic writers in this table: "
        f"{', '.join(writers) or 'none'}"
        + (" ('template' = mock templates, not LLM text)." if "template" in writers else ".")
        + " Facts = the structured fields given with a description (date, place, each person).",
        "",
    ]
    lines += [
        "| group | value | " + " | ".join(label for _, label in COLUMNS) + " |",
        "|---|---|" + "---|" * len(COLUMNS),
    ]
    for group, value, agg in table:
        lines.append(f"| {group} | {value} | " + " | ".join(str(agg[k]) for k, _ in COLUMNS) + " |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="generator.compare_real", description=__doc__)
    parser.add_argument("--real", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, nargs="+", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    text = render(compare(args.real, args.dataset))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
