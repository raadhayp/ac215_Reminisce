"""Command line: `python -m generator <step> ...` (also installed as `generator`).

    run      plan -> write -> media -> truth -> validate
    plan     sample family specs (no API calls)
    write    specs -> family.json (LLM in real mode, templates in mock mode)
    media    photos + voice notes
    truth    hidden ground truth -> --truth-out
    validate checks + report; exit 1 if the dataset fails

Every step reads its inputs from paths and writes its outputs to paths, so Milestone 3's
Vertex AI pipeline can run each one as a separate component. MOCK_MODELS (default true)
decides whether any paid call is made; nothing is paid without a cost estimate first.
"""

import argparse
import json
import sys
from pathlib import Path

from generator import llm_writer
from generator.config import config_hash, load_config
from generator.cost import CostGuardError
from generator.media import make_media
from generator.plan import build_plan
from generator.settings import GeneratorSettings, openai_client
from generator.specs import Labels, Plan, TruthPlan
from generator.truth import write_truth
from generator.validate import validate_dataset
from generator.write import write_dataset


def _embedder(settings: GeneratorSettings):
    """Embed texts with the same local model the processor uses."""
    from reminisce_common.embeddings import embed

    return lambda texts: embed(texts, model_name=settings.embedding_model)


def cmd_plan(args, config, settings) -> int:
    """Write specs.json and labels.json to --out, truth_specs.json to --truth-out."""
    plan, truth, labels = build_plan(config, config_hash(args.config))
    args.out.mkdir(parents=True, exist_ok=True)
    args.truth_out.mkdir(parents=True, exist_ok=True)
    (args.out / "specs.json").write_text(plan.model_dump_json(indent=2) + "\n")
    (args.out / "labels.json").write_text(labels.model_dump_json(indent=2) + "\n")
    (args.truth_out / "truth_specs.json").write_text(truth.model_dump_json(indent=2) + "\n")
    print(f"planned {len(plan.families)} families -> {args.out}")
    return 0


def cmd_write(args, config, settings) -> int:
    """family.json for every planned family, with validation and retries."""
    plan = Plan.model_validate_json((args.out / "specs.json").read_text())
    labels = Labels.model_validate_json((args.out / "labels.json").read_text())
    llm = model = None
    if not settings.mock_models:
        model = settings.writer_model()
        client = openai_client(settings)

        def llm(spec, feedback):
            return llm_writer.write_family(spec, feedback, settings, args.cache_dir, client)

    log = write_dataset(
        plan,
        labels,
        config,
        args.out,
        _embedder(settings),
        mock=settings.mock_models,
        llm=llm,
        model=model,
        yes=args.yes,
        workers=args.workers,
    )
    ok = sum(f.status == "ok" for f in log.families)
    print(f"wrote {ok}/{len(log.families)} families ({log.writer} writer)")
    return 0


def cmd_media(args, config, settings) -> int:
    """Photos and voice notes for every family under --out."""
    prices = config.prices if config else None
    limit = config.max_cost_usd if config else args.max_cost_usd
    counts = make_media(args.out, settings, prices, limit, yes=args.yes, workers=args.workers)
    if (args.out / "specs.json").exists():  # a generated dataset: keep the log for the report
        # Add to an earlier run's log, so filling a few missing files later keeps the
        # dataset's full media cost. `failed` is this run's only: earlier failures were redone.
        log_path = args.out / "media_log.json"
        total = json.loads(log_path.read_text()) if log_path.exists() else {}
        for key, value in counts.items():
            if key == "models":
                # The models of the latest run that made files; a run that only found
                # everything in place keeps the earlier record.
                if counts["photos"] or counts["voice_notes"]:
                    total[key] = value
            elif key == "failed":
                total[key] = value
            else:
                total[key] = round(total.get(key, 0) + value, 4)
        log_path.write_text(json.dumps(total, indent=2) + "\n")
    print(f"media: {counts}")
    if counts["failed"]:
        print(f"{counts['failed']} media calls failed; re-run `media` to fill the missing files")
        return 1
    return 0


def cmd_truth(args, config, settings) -> int:
    """Ground truth for every written family."""
    truth = TruthPlan.model_validate_json((args.truth_out / "truth_specs.json").read_text())
    n = write_truth(args.out, args.truth_out, truth.families, config)
    print(f"wrote ground truth for {n} families -> {args.truth_out}")
    return 0


def cmd_validate(args, config, settings) -> int:
    """All checks; report.json + report.md; exit 1 on failure."""
    report = validate_dataset(
        args.out,
        args.truth_out,
        config,
        config_hash(args.config),
        _embedder(settings),
        settings.embedding_model,
    )
    failed = [n for n, c in report["checks"].items() if c["status"] == "fail"]
    print(
        f"validation {'passed' if report['passed'] else 'FAILED: ' + ', '.join(failed)}"
        f" -> {args.out / 'report.md'}"
    )
    return 0 if report["passed"] else 1


def cmd_run(args, config, settings) -> int:
    """Every step in order; stops at the first failure."""
    for step in (cmd_plan, cmd_write, cmd_media, cmd_truth, cmd_validate):
        code = step(args, config, settings)
        if code:
            return code
    return 0


COMMANDS = {
    "run": cmd_run,
    "plan": cmd_plan,
    "write": cmd_write,
    "media": cmd_media,
    "truth": cmd_truth,
    "validate": cmd_validate,
}


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Command-line arguments; each step checks it has the paths it needs."""
    parser = argparse.ArgumentParser(prog="generator", description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=list(COMMANDS))
    parser.add_argument("--config", type=Path, help="configs/synthetic/<name>.yaml")
    parser.add_argument(
        "--out", type=Path, required=True, help="dataset folder, e.g. data/synthetic/generated/v2"
    )
    parser.add_argument(
        "--truth-out", type=Path, help="ground-truth folder, e.g. data/ground_truth/generated/v2"
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path("data/cache/generated/generator"),
        help="where LLM writer responses are cached",
    )
    parser.add_argument(
        "--max-cost-usd",
        type=float,
        default=0.0,
        help="cost limit for `media` when no --config is given",
    )
    parser.add_argument("--yes", action="store_true", help="allow spending above max_cost_usd")
    parser.add_argument(
        "--workers",
        type=int,
        default=8,
        help="API calls running at the same time (write and media)",
    )
    args = parser.parse_args(argv)
    if args.step != "media" and not args.config:
        parser.error(f"{args.step} needs --config")
    if args.step in ("run", "plan", "truth", "validate") and not args.truth_out:
        parser.error(f"{args.step} needs --truth-out")
    return args


def main(argv: list[str] | None = None) -> int:
    """Run one step; a cost-guard stop exits 2."""
    args = parse_args(sys.argv[1:] if argv is None else argv)
    config = load_config(args.config) if args.config else None
    settings = GeneratorSettings()
    try:
        return COMMANDS[args.step](args, config, settings)
    except CostGuardError as exc:
        print(f"stopped: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
