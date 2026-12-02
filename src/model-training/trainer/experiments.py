"""Experiments E1-E5, the model selection rule, the single test evaluation, and policy evaluation.

Each experiment is a W&B group. Results (metrics only, no models) are written as JSON under
src/model-training/experiments/results/, and `trainer report` turns them into
docs/examples/experiments.md. The selection rule is fixed in docs/model_selection.md before
any of this runs; `select()` implements exactly that text.

    E1  which model family?       six families, full features, default settings
    E2  which features matter?     HLR (and logistic) on growing feature sets
    E3  tuning                     a grid sweep per tunable family (<= 15 runs each)
    E4  wrong assumptions          train on one forgetting rule's families, test on the others
    E5  more data                  25 / 50 / 100% of training families
"""

import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

from reminisce_common.features import FEATURE_SETS
from trainer import evaluate, metrics, tracking, train
from trainer.models import SIMPLICITY

# Where results and figures go; `trainer experiments --results-dir/--figures-dir` change them
# (e.g. one folder per data version), the defaults are the Milestone 3 (v2) run.
RESULTS = Path(__file__).resolve().parents[1] / "experiments" / "results"
FIGURES = Path(__file__).resolve().parents[3] / "docs" / "examples" / "figures"
RULES = ("exponential", "power_law", "retrograde_gradient")
FAMILY_ORDER = ("constant", "per_memory", "logistic", "lightgbm", "mlp", "hlr")
TUNABLE = ("hlr", "logistic", "lightgbm", "mlp")
GRIDS = {
    "hlr": {"alpha": [0.0, 0.001, 0.01, 0.1], "l2": [1e-4, 1e-3, 1e-2]},  # 12 runs
    "logistic": {"C": [0.001, 0.01, 0.1, 1.0, 10.0]},  # 5 runs
    "lightgbm": {
        "num_leaves": [7, 15, 31],
        "learning_rate": [0.03, 0.1],
        "n_estimators": [100, 300],
    },  # 12 runs
    "mlp": {"hidden": ["16", "32", "64", "32-16"], "alpha": [1e-4, 1e-3, 1e-2]},  # 12 runs
}
LOG_LOSS_TIE = 0.005  # selection rule: within this, prefer the simpler model
ECE_TOLERANCE = 0.05  # selection rule: calibration must be within this


def _params(family: str, raw: dict) -> dict:
    """Grid values as model arguments (MLP hidden sizes are written '32-16')."""
    params = dict(raw)
    if family == "mlp" and isinstance(params.get("hidden"), str):
        params["hidden"] = [int(h) for h in params["hidden"].split("-")]
    return params


def _strip(result: dict) -> dict:
    """A result without the fitted model and predictions (for JSON)."""
    return {k: v for k, v in result.items() if k not in ("model", "predictions")}


def save(name: str, results: list[dict] | dict) -> None:
    """Write one experiment's results as JSON."""
    RESULTS.mkdir(parents=True, exist_ok=True)
    payload = [_strip(r) for r in results] if isinstance(results, list) else results
    (RESULTS / f"{name}.json").write_text(json.dumps(payload, indent=2, default=str) + "\n")


def load(name: str):
    """Read one experiment's results."""
    return json.loads((RESULTS / f"{name}.json").read_text())


def e1(df: pd.DataFrame, dv: str) -> list[dict]:
    """Every model family with default settings on the full feature set."""
    return [train.run(df, dv, fam, "full", group="E1", name=f"E1-{fam}") for fam in FAMILY_ORDER]


def e2(df: pd.DataFrame, dv: str) -> list[dict]:
    """HLR (and logistic, as a check) on feature sets that each add one group."""
    return [
        train.run(df, dv, fam, fs, group="E2", name=f"E2-{fam}-{fs}")
        for fam in ("hlr", "logistic")
        for fs in FEATURE_SETS
    ]


def _grid(grid: dict) -> list[dict]:
    """Every combination of a parameter grid, in a fixed order."""
    combos = [{}]
    for key, values in grid.items():
        combos = [{**c, key: v} for c in combos for v in values]
    return combos


def e3(df: pd.DataFrame, dv: str, families: tuple[str, ...] = TUNABLE) -> list[dict]:
    """A grid sweep per tunable family. Uses W&B sweeps when online, a plain loop offline.

    `families` lets one Vertex AI job run one family's grid (vertex/e3_vertex.sh).
    """
    results = []
    for fam in families:
        if tracking.mode() == "online":
            results += _wandb_sweep(df, dv, fam)
        else:
            for raw in _grid(GRIDS[fam]):
                results.append(
                    train.run(
                        df,
                        dv,
                        fam,
                        "full",
                        _params(fam, raw),
                        group="E3",
                        name=f"E3-{fam}-" + "-".join(f"{k}={v}" for k, v in raw.items()),
                        extra_config={"sweep": fam, **raw},
                    )
                )
    return results


def _wandb_sweep(df: pd.DataFrame, dv: str, fam: str) -> list[dict]:
    """Run one family's grid as a W&B sweep (the agent runs every combination once)."""
    import wandb

    config = {
        "name": f"E3-{fam}",
        "method": "grid",
        "metric": {"name": "val/log_loss", "goal": "minimize"},
        "parameters": {k: {"values": v} for k, v in GRIDS[fam].items()},
    }
    sweep_id = wandb.sweep(
        config, project=tracking.PROJECT, entity=os.environ.get("WANDB_ENTITY") or None
    )
    out: list[dict] = []

    def one_run():
        wb = wandb.init(group="E3", job_type="sweep")
        raw = {k: wb.config[k] for k in GRIDS[fam]}
        out.append(
            train.run(
                df,
                dv,
                fam,
                "full",
                _params(fam, raw),
                group="E3",
                name=f"E3-{fam}-" + "-".join(f"{k}={v}" for k, v in raw.items()),
                extra_config={"sweep": fam, "sweep_id": sweep_id},
                wb=wb,
            )
        )

    wandb.agent(
        sweep_id,
        function=one_run,
        project=tracking.PROJECT,
        entity=os.environ.get("WANDB_ENTITY") or None,
        count=len(_grid(GRIDS[fam])),
    )
    return out


def select(e1_results: list[dict], e3_results: list[dict]) -> dict:
    """The selection rule from docs/model_selection.md, applied to validation results.

    1. Each family's best run: lowest validation log-loss among its tuned runs (E3), or its
       E1 run for families with nothing to tune.
    2. Drop candidates with ECE above ECE_TOLERANCE.
    3. Lowest validation log-loss wins; any candidate within LOG_LOSS_TIE of it that is
       simpler (HLR < logistic < MLP < LightGBM) wins instead.
    4. Report whether the winner beats the per-memory rate on validation AUC.

    If no candidate passes step 2 there is no winner: "winner" is None and "reason" says why.
    """
    best = {}
    for r in e1_results:
        if r["family"] not in TUNABLE:
            best[r["family"]] = r
    for r in e3_results:
        cur = best.get(r["family"])
        if cur is None or r["metrics"]["log_loss"] < cur["metrics"]["log_loss"]:
            best[r["family"]] = r
    candidates = {f: r for f, r in best.items() if r["metrics"]["ece"] <= ECE_TOLERANCE}
    rejected = sorted(set(best) - set(candidates))
    per_memory_auc = best["per_memory"]["metrics"]["auc"]
    common = {
        "best_per_family": {
            f: {"params": r["params"], **r["metrics"], "run": r["name"]} for f, r in best.items()
        },
        "rejected_for_calibration": rejected,
        "per_memory_val_auc": per_memory_auc,
    }
    if not candidates:
        return {
            **common,
            "winner": None,
            "reason": f"every candidate has validation ECE above {ECE_TOLERANCE} (calibration)",
            "params": {},
            "winner_val": {},
            "within_tie": [],
            "lowest_log_loss": None,
            "beats_per_memory_auc": False,
        }
    lowest = min(r["metrics"]["log_loss"] for r in candidates.values())
    close = [f for f, r in candidates.items() if r["metrics"]["log_loss"] <= lowest + LOG_LOSS_TIE]
    winner = min(close, key=SIMPLICITY.index)
    return {
        **common,
        "winner": winner,
        "reason": None,
        "params": best[winner]["params"],
        "winner_val": best[winner]["metrics"],
        "within_tie": sorted(close, key=SIMPLICITY.index),
        "lowest_log_loss": lowest,
        "beats_per_memory_auc": best[winner]["metrics"]["auc"] > per_memory_auc,
    }


def e4(
    df: pd.DataFrame, dv: str, families: tuple[str, ...], train_rules: tuple[str, ...] = RULES
) -> list[dict]:
    """Generalization across forgetting rules: train on one rule's families, test on all.

    For each training rule, models are fit on that rule's train+val families and scored on
    that rule's held-out test families (the in-distribution reference) and on every family
    of each other rule (never seen in training).
    """
    pool = df["split"].isin(["train", "val"])
    out = []
    for train_rule in train_rules:
        train_mask = pool & (df["forgetting_rule"] == train_rule)
        if not train_mask.any():
            continue
        for fam in families:
            for rule in RULES:
                eval_mask = (
                    (df["split"] == "test") & (df["forgetting_rule"] == rule)
                    if rule == train_rule
                    else (df["forgetting_rule"] == rule)
                )
                if not eval_mask.any():
                    continue
                r = train.run(
                    df,
                    dv,
                    fam,
                    "full",
                    group="E4",
                    name=f"E4-{fam}-{train_rule}-on-{rule}",
                    eval_split="e4",
                    train_mask=train_mask,
                    eval_mask=eval_mask,
                    extra_config={"train_rule": train_rule, "test_rule": rule},
                )
                out.append({**r, "train_rule": train_rule, "test_rule": rule})
    return out


def e5(df: pd.DataFrame, dv: str, family: str, params: dict) -> list[dict]:
    """The selected family (and HLR) on 25 / 50 / 100% of training families."""
    train_fams = sorted(df.loc[df["split"] == "train", "family_id"].unique())
    rng = np.random.default_rng(0)
    order = list(rng.permutation(train_fams))
    out = []
    for fam, prm in {family: params, "hlr": {}}.items():
        for share in (0.25, 0.5, 1.0):
            keep = order[: max(1, round(len(order) * share))]
            mask = df["family_id"].isin(keep)
            r = train.run(
                df,
                dv,
                fam,
                "full",
                prm,
                group="E5",
                name=f"E5-{fam}-{int(share * 100)}",
                train_mask=mask,
                extra_config={"train_share": share},
            )
            out.append({**r, "train_share": share, "train_families": len(keep)})
    return out


def final_test(df: pd.DataFrame, dv: str, selection: dict, out_dir: str | None):
    """Fit the winner on train, score it on test once, save it (alias: candidate)."""
    r = train.run(
        df,
        dv,
        selection["winner"],
        "full",
        selection["params"],
        eval_split="test",
        group="final",
        name=f"final-{selection['winner']}",
        out=out_dir,
        aliases=("candidate",),
    )
    test = df[df["split"] == "test"]
    reliability = metrics.reliability(test["y"].to_numpy(), r["predictions"])
    tracking.calibration_figure(
        reliability, f"{selection['winner']} on test families", FIGURES / "calibration_test.png"
    )
    oracle = metrics.evaluate(test["y"].to_numpy(), test["true_p"].to_numpy())
    per_memory = evaluate.per_memory_report(test, r["predictions"])
    result = {**_strip(r), "reliability": reliability, "oracle_true_p": oracle}
    return {**result, "per_memory": per_memory}, r["model"]


def policy_evaluation(
    model, patients, families: pd.DataFrame, seeds: list[int], n_sessions: int
) -> dict:
    """Policies on held-out people (validation + test families) with the selected model."""
    profiles = {r.family_id: (r.forgetting_rule, r.profile) for r in families.itertuples()}
    cards = evaluate.compare_policies(
        patients, evaluate.predictor(model), seeds, n_sessions, profiles
    )
    evaluate.trajectory_figure(cards, FIGURES / "trajectory.png")
    diffs = pd.concat(
        [
            evaluate.paired_differences(cards, a, b, by=by)
            for a, b in (
                ("adaptive", "baseline"),
                ("adaptive_select", "baseline"),
                ("adaptive", "random"),
                ("baseline", "random"),
            )
            for by in (None, "forgetting_rule", "profile")
        ],
        ignore_index=True,
    )
    example = cards[(cards.policy == "adaptive") & (cards.session_index == 10)].iloc[0]
    return {
        "seeds": seeds,
        "sessions": n_sessions,
        "families": sorted(p.family_id for p in patients),
        "means": cards.groupby("policy")[list(evaluate.METRICS) + ["coverage_ok"]]
        .mean()
        .reset_index()
        .to_dict("records"),
        "differences": diffs.to_dict("records"),
        "sensitivity": evaluate.sensitivity(cards).to_dict("records"),
        "sensitivity_select": evaluate.sensitivity(cards, "adaptive_select").to_dict("records"),
        "example_session": example.to_dict(),
        "units": int(cards.groupby(["family_id", "seed"]).ngroups),
    }
