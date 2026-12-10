"""Recall-model trainer CLI.

    python -m trainer featurize   --data DIR|gs://  --out DIR|gs://
    python -m trainer train       --data DIR|gs://  --config configs/NAME.yaml --out DIR|gs://
                                  [--eval-split val|test] [--alias candidate]
    python -m trainer experiments --data DIR [--steps E1,E2,E3,select,E4,E5,final,policy]
                                  [--results-dir DIR|gs://] [--figures-dir DIR]
                                  [--e3-families hlr,mlp]
    python -m trainer report      [--results-dir DIR] [--out FILE]
                                  (results JSON -> docs/examples/experiments.md)

Pipeline steps (src/ml-workflow and `make pipeline-local`; see trainer/pipeline_steps.py):

    python -m trainer simulate  --inputs DIR|gs:// --out DIR|gs:// [--seeds 1,2,3] [--sessions 30]
    python -m trainer evaluate  --data DIR|gs:// --model DIR|gs:// --out DIR|gs:// [--models-root R]
    python -m trainer register  --model DIR|gs:// --evaluation DIR|gs:// --models-root DIR|gs://

--data is a session-simulator output directory (or a featurize output). W&B settings come
from WANDB_* environment variables; without a key runs are logged offline.
"""

import argparse
import json
import sys
import tempfile
from pathlib import Path

import pandas as pd
import yaml

from trainer import data, experiments, io, pipeline_steps, report, train

REPO = Path(__file__).resolve().parents[3]


def load_features(path: str) -> tuple[pd.DataFrame, dict]:
    """Featurized rows with splits, plus the dataset manifest (featurizes if needed)."""
    try:
        df = io.read_parquet(path, "features.parquet")
        manifest = json.loads(io.read_text(path, "manifest.json"))
        return df, manifest
    except FileNotFoundError:
        ds = data.load_dataset(path)
        return data.with_splits(data.featurize(ds), ds["families"]), ds["manifest"]


def cmd_featurize(args) -> int:
    """Write features.parquet (with splits) and the manifest to --out."""
    df, manifest = load_features(args.data)
    with tempfile.TemporaryDirectory() as tmp:
        df.to_parquet(Path(tmp) / "features.parquet", index=False)
        (Path(tmp) / "manifest.json").write_text(json.dumps(manifest, indent=2))
        io.upload_dir(Path(tmp), args.out)
    print(
        json.dumps(
            {
                "rows": len(df),
                "by_split": df.groupby("split").size().to_dict(),
                "data_version": manifest["data_version"],
            }
        )
    )
    return 0


def cmd_train(args) -> int:
    """Train one model from a YAML config; save it to --out and log it to W&B."""
    cfg = yaml.safe_load(Path(args.config).read_text())
    df, manifest = load_features(args.data)
    result = train.run(
        df,
        manifest["data_version"],
        cfg["family"],
        cfg.get("feature_set", "full"),
        cfg.get("params") or {},
        cfg.get("seed", 0),
        eval_split=args.eval_split,
        group=cfg.get("group", "train"),
        name=cfg.get("name"),
        out=args.out,
        aliases=tuple(args.alias),
    )
    print(json.dumps({k: result[k] for k in ("name", "family", "metrics", "run_url")}, indent=2))
    return 0


def _e3_results() -> tuple[list[dict], str]:
    """E3 results: E3.json, else the per-family E3-<family>.json files from Vertex AI jobs.

    With neither, selection uses the E1 default-settings runs and says so.
    """
    if (experiments.RESULTS / "E3.json").is_file():
        return experiments.load("E3"), "E3"
    parts = sorted(experiments.RESULTS.glob("E3-*.json"))
    if parts:
        return [r for f in parts for r in experiments.load(f.stem)], "E3 (per-family jobs)"
    return experiments.load("E1"), "none: E3 not run, E1 default settings used"


def cmd_experiments(args) -> int:
    """Run the requested experiment steps in order, saving each step's results.

    --results-dir may be a gs:// URI (a Vertex AI job): results are written to a local
    folder first and uploaded at the end.
    """
    remote = io.is_remote(args.results_dir) if args.results_dir else False
    if args.results_dir:
        experiments.RESULTS = Path(tempfile.mkdtemp()) if remote else Path(args.results_dir)
    if args.figures_dir:
        experiments.FIGURES = Path(args.figures_dir)
    df, manifest = load_features(args.data)
    dv = manifest["data_version"]
    steps = [s.strip() for s in args.steps.split(",")]
    if "E1" in steps:
        experiments.save("E1", experiments.e1(df, dv))
    if "E2" in steps:
        experiments.save("E2", experiments.e2(df, dv))
    if "E3" in steps:
        fams = tuple(_csv(args.e3_families)) if args.e3_families else experiments.TUNABLE
        name = "E3" if fams == experiments.TUNABLE else "E3-" + "-".join(fams)
        experiments.save(name, experiments.e3(df, dv, fams))
    if "select" in steps:
        e3, tuning = _e3_results()
        experiments.save(
            "selection", {**experiments.select(experiments.load("E1"), e3), "tuning": tuning}
        )
    selection = (
        experiments.load("selection")
        if "select" in steps or any(s in steps for s in ("E4", "E5", "final", "policy"))
        else None
    )
    if (
        selection
        and selection["winner"] is None
        and any(s in steps for s in ("E4", "E5", "final", "policy"))
    ):
        raise SystemExit(f"no model selected: {selection['reason']}")
    if "E4" in steps:
        fams = tuple(
            dict.fromkeys(("hlr", "per_memory", "logistic", "lightgbm", selection["winner"]))
        )
        experiments.save("E4", experiments.e4(df, dv, fams))
    if "E5" in steps:
        experiments.save("E5", experiments.e5(df, dv, selection["winner"], selection["params"]))
    if "final" in steps or "policy" in steps:
        final, model = experiments.final_test(df, dv, selection, args.model_out)
        experiments.save("final", {**final, "data_version": dv, "manifest": manifest})
        if "policy" in steps:
            from simulator.patient import load_patients

            held = set(df.loc[df["split"].isin(["val", "test"]), "family_id"])
            patients = [
                p
                for p in load_patients(
                    REPO / "data" / "synthetic",
                    REPO / "data" / "ground_truth",
                    manifest["config"]["generated"],
                )
                if p.family_id in held
            ]
            families = df[["family_id", "forgetting_rule", "profile"]].drop_duplicates()
            seeds = list(range(101, 101 + args.policy_seeds))
            experiments.save(
                "policy",
                experiments.policy_evaluation(
                    model, patients, families, seeds, args.policy_sessions
                ),
            )
    if remote:
        io.upload_dir(experiments.RESULTS, args.results_dir)
    return 0


def cmd_report(args) -> int:
    """Regenerate docs/examples/experiments.md (or --out) from the saved results.

    With --compare label=DIR,label=DIR, write a side-by-side page of those folders instead.
    """
    if args.compare:
        if not args.out:
            raise SystemExit("report --compare needs --out (the page to write)")
        versions = dict(item.split("=", 1) for item in _csv(args.compare))
        out = report.compare(
            {k: Path(v) for k, v in versions.items()}, Path(args.out), args.note or ""
        )
        print(f"wrote {out}")
        return 0
    if args.results_dir:
        experiments.RESULTS = Path(args.results_dir)
    if args.figures_dir:
        experiments.FIGURES = Path(args.figures_dir)
    out = report.write(
        Path(args.out) if args.out else REPO / "docs" / "examples" / "experiments.md"
    )
    print(f"wrote {out}")
    return 0


def _csv(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


def cmd_simulate(args) -> int:
    """Simulate a training dataset from an inputs bundle (synthetic/ + ground_truth/)."""
    manifest = pipeline_steps.simulate(
        args.inputs,
        args.out,
        _csv(args.generated),
        _csv(args.policies),
        [int(s) for s in _csv(args.seeds)],
        args.sessions,
    )
    print(json.dumps({"data_version": manifest["data_version"], **manifest["counts"]}))
    return 0


def cmd_evaluate(args) -> int:
    """Validation metrics and the promotion gate for one trained model."""
    report_ = pipeline_steps.evaluate(args.data, args.model, args.out, args.models_root)
    print(json.dumps({"val": report_["val"], "gate": report_["gate"]}, indent=2))
    return 0


def cmd_register(args) -> int:
    """Copy the model into the registry folder and set its alias (production or candidate)."""
    reg = pipeline_steps.register(args.model, args.evaluation, args.models_root)
    print(
        json.dumps(
            {
                k: reg[k]
                for k in ("model_version", "model_uri", "alias", "reasons", "wandb_artifact")
            },
            indent=2,
        )
    )
    return 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="trainer", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    f = sub.add_parser("featurize", help="feature rows with splits")
    f.add_argument("--data", required=True)
    f.add_argument("--out", required=True)
    t = sub.add_parser("train", help="train one model from a config")
    t.add_argument("--data", required=True)
    t.add_argument("--config", required=True)
    t.add_argument("--out", required=True)
    t.add_argument("--eval-split", default="val", choices=["val", "test"])
    t.add_argument("--alias", action="append", default=[], help="W&B artifact alias")
    e = sub.add_parser("experiments", help="run E1-E5, selection, final test, policies")
    e.add_argument("--data", required=True)
    e.add_argument("--steps", default="E1,E2,E3,select,E4,E5,final,policy")
    e.add_argument("--model-out", default=None, help="where to save the selected model")
    e.add_argument("--policy-seeds", type=int, default=10)
    e.add_argument("--policy-sessions", type=int, default=30)
    e.add_argument("--results-dir", default=None, help="default experiments/results (or gs://)")
    e.add_argument("--figures-dir", default=None, help="default docs/examples/figures")
    e.add_argument(
        "--e3-families", default=None, help="E3 for these families only (Vertex fan-out)"
    )
    rp = sub.add_parser("report", help="write docs/examples/experiments.md")
    rp.add_argument("--results-dir", default=None)
    rp.add_argument("--out", default=None)
    rp.add_argument("--figures-dir", default=None, help="default docs/examples/figures")
    rp.add_argument(
        "--compare", default=None, help="v2=DIR,v3=DIR: side-by-side page (needs --out)"
    )
    rp.add_argument("--note", default=None, help="a line shown under the --compare title")
    s = sub.add_parser("simulate", help="simulated sessions from synthetic/ + ground_truth/")
    s.add_argument("--inputs", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--generated", default="v2")
    s.add_argument("--policies", default="baseline,random")
    s.add_argument("--seeds", default="1,2,3")
    s.add_argument("--sessions", type=int, default=30)
    v = sub.add_parser("evaluate", help="validation metrics + promotion gate")
    v.add_argument("--data", required=True)
    v.add_argument("--model", required=True)
    v.add_argument("--out", required=True)
    v.add_argument("--models-root", help="re-score the production model on the same rows")
    r = sub.add_parser("register", help="register a model as production or candidate")
    r.add_argument("--model", required=True)
    r.add_argument("--evaluation", required=True)
    r.add_argument("--models-root", required=True)
    return parser.parse_args(argv)


COMMANDS = {
    "featurize": cmd_featurize,
    "train": cmd_train,
    "experiments": cmd_experiments,
    "report": cmd_report,
    "simulate": cmd_simulate,
    "evaluate": cmd_evaluate,
    "register": cmd_register,
}


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    pipeline_steps.load_wandb_key_from_secret()  # Vertex: key from Secret Manager
    return COMMANDS[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
