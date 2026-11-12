"""Session simulator CLI.

    simulator dataset --out DIR [--generated v2] [--policies baseline,random] [--seeds 1,2,3]
                      [--sessions 30]
        Simulate every seed (and generated) family and write a training dataset:
        sessions.parquet, attempts.parquet, memories.parquet, families.parquet, manifest.json.

    simulator to-db [--sessions 12] [--seed 1]
        Write simulated baseline sessions for the seed families into the local Postgres, so
        the app's Session tab and the adaptive endpoint have history. Replaces only rows it
        wrote earlier (stop_reason = 'simulated').

Paths default to the repo layout (data/synthetic, data/ground_truth). Ground truth is read
here and in the evaluator only.
"""

import argparse
import dataclasses
import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

from simulator.patient import inputs_hash, load_patients
from simulator.policies import BaselinePolicy, RandomPolicy
from simulator.simulate import simulate

REPO = Path(__file__).resolve().parents[3]
POLICIES = {"baseline": BaselinePolicy, "random": RandomPolicy}


def data_version(synthetic_dir: Path, truth_dir: Path, config: dict) -> str:
    """sim-<inputs hash>-<config hash>: changes if any family, truth file or setting changes."""
    cfg = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()[:6]
    return f"sim-{inputs_hash(synthetic_dir, truth_dir, config['generated'])}-{cfg}"


def build_dataset(
    out: Path,
    synthetic_dir: Path,
    truth_dir: Path,
    generated: list[str],
    policies: list[str],
    seeds: list[int],
    n_sessions: int,
) -> dict:
    """Simulate every (family, policy, seed) and write the parquet files into `out` only."""
    patients = load_patients(synthetic_dir, truth_dir, generated)
    sessions, attempts = [], []
    for patient in patients:
        for name in policies:
            for seed in seeds:
                s, a = simulate(patient, POLICIES[name](), n_sessions, seed)
                sessions += s
                attempts += a
    memories = [
        {
            **{k: v for k, v in dataclasses.asdict(m).items() if k != "people"},
            "people": sorted(m.people),
        }
        for p in patients
        for m in p.memories
    ]
    # Evaluation metadata about each simulated person (used for splits and breakdowns, never
    # as a feature).
    families = [
        {"family_id": p.family_id, "forgetting_rule": p.forgetting_rule, "profile": p.profile}
        for p in patients
    ]
    config = {"generated": generated, "policies": policies, "seeds": seeds, "sessions": n_sessions}
    manifest = {
        "data_version": data_version(synthetic_dir, truth_dir, config),
        "config": config,
        "counts": {
            "families": len(patients),
            "memories": len(memories),
            "sessions": len(sessions),
            "attempts": len(attempts),
        },
    }
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(sessions).to_parquet(out / "sessions.parquet", index=False)
    pd.DataFrame(attempts).to_parquet(out / "attempts.parquet", index=False)
    pd.DataFrame(memories).to_parquet(out / "memories.parquet", index=False)
    pd.DataFrame(families).to_parquet(out / "families.parquet", index=False)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def _csv(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Command-line arguments."""
    parser = argparse.ArgumentParser(prog="simulator", description=__doc__.splitlines()[0])
    parser.add_argument("--synthetic-dir", type=Path, default=REPO / "data" / "synthetic")
    parser.add_argument("--truth-dir", type=Path, default=REPO / "data" / "ground_truth")
    sub = parser.add_subparsers(dest="command", required=True)
    ds = sub.add_parser("dataset", help="simulate a training dataset")
    ds.add_argument("--out", type=Path, required=True)
    ds.add_argument("--generated", type=_csv, default=["v2"])
    ds.add_argument("--policies", type=_csv, default=["baseline", "random"])
    ds.add_argument("--seeds", type=lambda v: [int(x) for x in _csv(v)], default=[1, 2, 3])
    ds.add_argument("--sessions", type=int, default=30)
    db = sub.add_parser("to-db", help="write seed-family baseline sessions into Postgres")
    db.add_argument("--sessions", type=int, default=12)
    db.add_argument("--seed", type=int, default=1)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run one subcommand."""
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if args.command == "dataset":
        manifest = build_dataset(
            args.out,
            args.synthetic_dir,
            args.truth_dir,
            args.generated,
            args.policies,
            args.seeds,
            args.sessions,
        )
        print(json.dumps(manifest, indent=2))
        return 0
    from simulator.to_db import write_seed_sessions

    print(write_seed_sessions(args.synthetic_dir, args.truth_dir, args.sessions, args.seed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
