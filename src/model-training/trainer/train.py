"""Train one recall model on featurized rows, score it, save it and log it to W&B."""

import datetime as dt
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from reminisce_common.features import FEATURE_SETS
from trainer import io, metrics, tracking
from trainer.models import make_model
from trainer.models.base import save_model


def fit_and_score(
    df: pd.DataFrame,
    family: str,
    feature_set: str,
    params: dict | None,
    seed: int,
    train_mask: pd.Series,
    eval_mask: pd.Series,
):
    """Fit on train rows, predict eval rows; returns (model, metrics dict, eval predictions)."""
    model = make_model(family, list(FEATURE_SETS[feature_set]), params, seed)
    train, held = df[train_mask], df[eval_mask]
    model.fit(train, train["y"].to_numpy())
    p = model.predict_proba(held)
    return model, metrics.evaluate(held["y"].to_numpy(), p), p


def weights_of(model) -> dict | None:
    """The model's feature weights or importances, if it has any."""
    return model.weights() if hasattr(model, "weights") else None


def run(
    df: pd.DataFrame,
    data_version: str,
    family: str,
    feature_set: str = "full",
    params: dict | None = None,
    seed: int = 0,
    eval_split: str = "val",
    group: str = "train",
    name: str | None = None,
    out: str | None = None,
    train_mask: pd.Series | None = None,
    eval_mask: pd.Series | None = None,
    aliases: tuple[str, ...] = (),
    extra_config: dict | None = None,
    wb=None,
) -> dict:
    """One full training run: fit, score, W&B log (config, metrics, plot, weights, model).

    By default trains on the `train` split and scores on `eval_split`. Experiments pass their
    own masks (e.g. E4 trains on one forgetting rule only), and sweeps pass the run their
    agent started (`wb`). Returns a result dict.
    """
    train_mask = df["split"] == "train" if train_mask is None else train_mask
    eval_mask = df["split"] == eval_split if eval_mask is None else eval_mask
    name = name or f"{family}-{feature_set}"
    config = {
        "family": family,
        "feature_set": feature_set,
        "features": list(FEATURE_SETS[feature_set]),
        "params": params or {},
        "seed": seed,
        "eval_split": eval_split,
        "data_version": data_version,
        "train_rows": int(train_mask.sum()),
        "train_families": int(df.loc[train_mask, "family_id"].nunique()),
        **(extra_config or {}),
    }
    if wb is None:
        wb = tracking.start(name, group, config)
    else:  # a run a W&B sweep agent already started
        wb.name = name
        wb.config.update({**config, "git_commit": tracking.git_commit()}, allow_val_change=True)
    model, scores, preds = fit_and_score(
        df, family, feature_set, params, seed, train_mask, eval_mask
    )
    scored = {f"{eval_split}/{k}": v for k, v in scores.items()}
    with tempfile.TemporaryDirectory() as tmp:
        model_dir = Path(tmp) / "model"
        reliability = metrics.reliability(df.loc[eval_mask, "y"].to_numpy(), preds)
        figure = tracking.calibration_figure(
            reliability, f"{name} ({eval_split})", Path(tmp) / "calibration.png"
        )
        tracking.log_run(wb, scored, weights_of(model), figure)
        meta = {
            "model_version": f"{family}-{data_version}-{wb.id}",
            "data_version": data_version,
            "git_commit": tracking.git_commit(),
            "wandb_run_url": wb.url if tracking.mode() == "online" else None,
            "wandb_run_id": wb.id,
            "trained_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
            "feature_set": feature_set,
            "metrics": scored,
            "reliability": reliability,
        }
        save_model(model, model_dir, meta)
        (model_dir / "calibration.png").write_bytes(figure.read_bytes())
        tracking.log_model(wb, model_dir, f"recall-{family}", meta, list(aliases))
        if out:
            io.upload_dir(model_dir, out)
    wb.finish()
    return {
        "name": name,
        "group": group,
        "family": family,
        "feature_set": feature_set,
        "params": params or {},
        "metrics": scores,
        "run_id": meta["wandb_run_id"],
        "run_url": meta["wandb_run_url"],
        "model": model,
        "predictions": np.asarray(preds),
    }
