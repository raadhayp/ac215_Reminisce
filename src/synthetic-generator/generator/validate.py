"""Step 5, validate: every check over the finished dataset, then report.json and report.md.

Returns pass/fail; the CLI exits non-zero on fail, so `make` and CI stop on a bad dataset.
"""

import json
from pathlib import Path

from generator import checks
from generator.config import GeneratorConfig
from generator.cost import text_cost
from generator.specs import Labels, Plan, TruthPlan, WriteLog
from reminisce_common.family_data import SyntheticFamily


def run_models(write_log: WriteLog, media_log: dict, embedding_model: str) -> dict:
    """The models that actually produced this dataset, read from its logs."""
    media = media_log.get("models") or {}
    return {
        "writer": write_log.model if write_log.writer == "llm" else "template (mock)",
        "image": media.get("image", "not recorded"),
        "tts": media.get("tts", "not recorded"),
        "embedding": embedding_model,
    }


def style_groups(
    families: dict[str, SyntheticFamily], specs: dict, labels: Labels, write_log: WriteLog
) -> dict[str, dict[str, list[str]]]:
    """Non-sparse notes grouped by the writer that wrote them and by each persona trait."""
    sparse = {(s.family_id, s.memory_key, s.upload) for s in labels.sparse_items}
    writer_of = {f.family_id: f.writer or write_log.writer for f in write_log.families}
    groups: dict[str, dict[str, list[str]]] = {"all": {"all": []}, "writer": {}}
    for fid, family in families.items():
        personas = specs[fid].personas
        for memory in family.memories:
            for i, up in enumerate(memory.uploads):
                if (fid, memory.memory_key, i) in sparse:
                    continue
                groups["all"]["all"].append(up.notes)
                groups["writer"].setdefault(writer_of.get(fid, "unknown"), []).append(up.notes)
                for trait, value in personas.get(up.uploader, {}).items():
                    groups.setdefault(trait, {}).setdefault(value, []).append(up.notes)
    return groups


def load_json(path: Path) -> dict:
    return json.loads(path.read_text())


def validate_dataset(
    out: Path,
    truth_out: Path,
    config: GeneratorConfig,
    config_hash: str,
    embed: checks.Embedder,
    embedding_model: str,
) -> dict:
    """Run the checks, write report.json and report.md into `out`, and return the report.

    The models in the report come from the dataset's own logs (write_log.json, media_log.json),
    not from the current settings: validating a real dataset later in mock mode must not
    relabel it. Only the embedding model is the current one, because validation uses it.
    """
    plan = Plan.model_validate(load_json(out / "specs.json"))
    labels_all = Labels.model_validate(load_json(out / "labels.json"))
    truth = TruthPlan.model_validate(load_json(truth_out / "truth_specs.json"))
    write_log = WriteLog.model_validate(load_json(out / "write_log.json"))
    media_log = load_json(out / "media_log.json") if (out / "media_log.json").exists() else {}

    family_files = sorted((out / "families").glob("*/family.json"))
    present = {f.parent.name for f in family_files}
    specs = [s for s in plan.families if s.family_id in present]
    truths = [t for t in truth.families if t.family_id in present]
    labels = Labels(dataset=labels_all.dataset)
    for fid in sorted(present):
        part = labels_all.for_family(fid)
        labels.same_event_pairs += part.same_event_pairs
        labels.aliases += part.aliases
        labels.near_miss_pairs += part.near_miss_pairs
        labels.sparse_items += part.sparse_items

    results: dict[str, list[str]] = {
        name: [] for name in (*checks.FAMILY_CHECKS, *checks.CORPUS_CHECKS)
    }
    families: dict[str, SyntheticFamily] = {}
    by_spec = {s.family_id: s for s in specs}
    for path in family_files:
        data = load_json(path)
        fid = path.parent.name
        found = checks.check_family(
            data, path.parent, by_spec[fid], labels.for_family(fid), config, embed, check_files=True
        )
        for name, problems in found.items():
            results[name] += [f"{fid}: {p}" for p in problems]
        if not found["schema"]:
            families[fid] = SyntheticFamily.model_validate(data)

    notes = {fid: [u.notes for m in f.memories for u in m.uploads] for fid, f in families.items()}
    results["template_collapse"], share = checks.template_collapse_problems(
        notes, config, write_log.writer
    )
    groups = style_groups(families, by_spec, labels, write_log)
    results["style_diversity"], style = checks.style_diversity_problems(
        groups, len(families), config
    )
    axes = checks.coverage_axes(specs, truths, config)
    results["coverage"] = checks.coverage_problems(axes, len(specs), config)
    realized, mismatches = checks.realized_hard_cases(families, labels)
    n_uploads = sum(len(m.uploads) for f in families.values() for m in f.memories)
    wanted = checks.hard_case_targets(config, len(families), n_uploads)
    results["hard_cases"] = mismatches + checks.hard_case_rate_problems(
        realized, wanted, len(families), config
    )
    results["isolation_files"] = checks.isolation_file_problems(out, truth_out)

    status = {
        name: ("skipped" if problems == [checks.SKIPPED] else "pass" if not problems else "fail")
        for name, problems in results.items()
    }
    if mismatches:
        status["hard_cases"] = "fail"
    passed = all(s != "fail" for s in status.values())
    tokens_in = sum(f.input_tokens for f in write_log.families)
    tokens_out = sum(f.output_tokens for f in write_log.families)
    report = {
        "dataset": config.dataset,
        "passed": passed,
        "seed": config.seed,
        "config_hash": config_hash,
        "reference_year": config.reference_year,
        "models": run_models(write_log, media_log, embedding_model),
        "writer": write_log.writer,
        "prompt_version": write_log.prompt_version,
        "counts": {
            "families_planned": len(plan.families),
            "families_written": len(families),
            "families_dropped": sum(f.status == "dropped" for f in write_log.families),
            "memories": sum(len(f.memories) for f in families.values()),
            "uploads": n_uploads,
            "voice_notes": sum(
                1 for f in families.values() for m in f.memories for u in m.uploads if u.voice_note
            ),
            "people": sum(len(f.people) for f in families.values()),
        },
        "retries": {
            "families_needing_retries": sum(f.attempts > 1 for f in write_log.families),
            "total_attempts": sum(f.attempts for f in write_log.families),
        },
        "dropped": [
            {"family_id": f.family_id, "last_problems": f.problems[-1] if f.problems else []}
            for f in write_log.families
            if f.status == "dropped"
        ],
        "checks": {name: {"status": status[name], "problems": results[name]} for name in results},
        "repeated_5gram_share": round(share, 4),
        "distributions": {
            axis: {"target": _round(t), "realized": _round(r)} for axis, (t, r) in axes.items()
        },
        "hard_cases": {"configured": wanted, "realized": realized},
        "writers": writer_summary(write_log, config),
        "style": style,
        "cost_usd": {
            "write_actual": round(
                sum(
                    text_cost(config.prices.writer(f.writer), f.input_tokens, f.output_tokens)
                    for f in write_log.families
                ),
                4,
            ),
            "write_tokens": {"input": tokens_in, "output": tokens_out},
            "write_replayed": round(
                sum(
                    text_cost(
                        config.prices.writer(f.writer),
                        f.cached_input_tokens,
                        f.cached_output_tokens,
                    )
                    for f in write_log.families
                ),
                4,
            ),
            "media_estimate": media_log.get("estimate_usd", 0.0),
            "media_actual": media_log.get("actual_usd", 0.0),
        },
    }
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    (out / "report.md").write_text(render_markdown(report))
    return report


def writer_summary(write_log: WriteLog, config: GeneratorConfig) -> list[dict]:
    """Per provider: planned and saved families, fallbacks, drops, models and paid cost."""
    rows: dict[str, dict] = {}
    for f in write_log.families:
        for key, field in ((f.planned_writer, "planned"), (f.writer, "written")):
            if key:
                row = rows.setdefault(
                    key,
                    {"planned": 0, "written": 0, "fell_back": 0, "dropped": 0, "models": set()},
                )
                row[field] += 1
        planned = f.planned_writer or f.writer
        if planned and planned in rows:
            rows[planned]["fell_back"] += bool(f.fallback)
            rows[planned]["dropped"] += f.status == "dropped"
        if f.writer and f.model:
            rows[f.writer]["models"].add(f.model)
    for name, row in rows.items():
        mine = [f for f in write_log.families if f.writer == name]
        row["cost_usd"] = round(
            sum(
                text_cost(config.prices.writer(name), f.input_tokens, f.output_tokens) for f in mine
            ),
            4,
        )
        row["models"] = sorted(row["models"])
    return [{"writer": name, **row} for name, row in sorted(rows.items())]


def _round(shares: dict[str, float]) -> dict[str, float]:
    return {k: round(v, 3) for k, v in shares.items()}


def render_markdown(report: dict) -> str:
    """A readable report: summary, every check, distributions, hard cases, cost."""
    c = report["counts"]
    lines = [
        f"# Synthetic dataset `{report['dataset']}`: {'PASSED' if report['passed'] else 'FAILED'}",
        "",
        f"Seed {report['seed']}, config `{report['config_hash']}`, reference year "
        f"{report['reference_year']}, writer `{report['writer']}` ({report['prompt_version']}).",
        "",
        "Models: " + ", ".join(f"{k} `{v}`" for k, v in report["models"].items()) + ".",
        "",
        "| Families planned | Written | Dropped | Memories | Uploads | Voice notes | People |",
        "|---|---|---|---|---|---|---|",
        f"| {c['families_planned']} | {c['families_written']} | {c['families_dropped']} | "
        f"{c['memories']} | {c['uploads']} | {c['voice_notes']} | {c['people']} |",
        "",
        f"Retries: {report['retries']['families_needing_retries']} families needed more than one "
        f"attempt ({report['retries']['total_attempts']} attempts in total).",
        "",
        "## Checks",
        "",
        "| Check | Result | Problems |",
        "|---|---|---|",
    ]
    for name, result in report["checks"].items():
        status = result["status"].upper()
        if result["status"] == "skipped":
            status = "SKIPPED (n too small)"
        shown = [p for p in result["problems"] if p != "skipped: n too small"]
        lines.append(f"| {name} | {status} | {len(shown)} |")
    failing = [(n, r) for n, r in report["checks"].items() if r["status"] == "fail"]
    for name, result in failing:
        lines += ["", f"### {name}", ""] + [f"- {p}" for p in result["problems"][:20]]
        if len(result["problems"]) > 20:
            lines.append(f"- ... and {len(result['problems']) - 20} more (see report.json)")
    if report["dropped"]:
        lines += ["", "## Dropped families", ""]
        lines += [
            f"- {d['family_id']}: {'; '.join(d['last_problems'][:3])}" for d in report["dropped"]
        ]
    lines += [
        "",
        "## Distributions (target vs realized share)",
        "",
        f"Template collapse: {report['repeated_5gram_share']:.3f} of distinct 5-word phrases "
        "appear in more than one family.",
    ]
    for axis, d in report["distributions"].items():
        lines += ["", f"**{axis}**", "", "| Value | Target | Realized |", "|---|---|---|"]
        for key in sorted(set(d["target"]) | set(d["realized"])):
            lines.append(
                f"| {key} | {d['target'].get(key, 0):.2f} | {d['realized'].get(key, 0):.2f} |"
            )
    hc = report["hard_cases"]
    lines += [
        "",
        "## Hard cases (labeled in labels.json)",
        "",
        "| Case | Configured | Realized |",
        "|---|---|---|",
    ]
    for kind, count in hc["configured"].items():
        lines.append(f"| {kind} | {count} | {hc['realized'].get(kind, 0)} |")
    lines += [
        "",
        "## Writers",
        "",
        "| Writer | Planned | Written | Fell back | Dropped | Models | Paid (USD) |",
        "|---|---|---|---|---|---|---|",
    ]
    for w in report["writers"]:
        lines.append(
            f"| {w['writer']} | {w['planned']} | {w['written']} | {w['fell_back']} | "
            f"{w['dropped']} | {', '.join(w['models']) or '-'} | {w['cost_usd']:.2f} |"
        )
    lines += [
        "",
        "## Style (non-sparse notes)",
        "",
        "STTR is the type-token ratio over 100-word windows (higher = more varied vocabulary).",
        "",
        "| Group | Value | Notes | Mean words | SD words | Length CV | STTR |",
        "|---|---|---|---|---|---|---|",
    ]
    for axis, by_value in report["style"].items():
        for value, m in by_value.items():
            lines.append(
                f"| {axis} | {value} | {m['notes']} | {m['mean_words']} | {m['sd_words']} | "
                f"{m['length_cv']} | {m['sttr'] if m['sttr'] is not None else '-'} |"
            )
    cost = report["cost_usd"]
    lines += [
        "",
        "## Cost (USD)",
        "",
        f"Writing: ${cost['write_actual']:.2f} paid in the run that wrote this dataset "
        f"({cost['write_tokens']['input']} input and {cost['write_tokens']['output']} output "
        f"tokens), plus ${cost['write_replayed']:.2f} of responses replayed from the cache "
        "(paid for in an earlier run). Media: estimated "
        f"${cost['media_estimate']:.2f}, actual ${cost['media_actual']:.2f}.",
        "",
    ]
    return "\n".join(lines)
