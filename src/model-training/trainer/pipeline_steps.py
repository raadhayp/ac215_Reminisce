"""The pipeline steps that wrap the trainer: simulate, evaluate, register.

The Vertex AI pipeline (src/ml-workflow) and `make pipeline-local` run the same CLI commands:

    simulate  -> featurize -> train -> evaluate -> register

Every path may be local or gs://. On Vertex, pipeline artifacts are also visible as local
files under /gcs/<bucket>/ (Cloud Storage FUSE), so the steps only ever see paths.

The registry decision (register) follows docs/model_selection.md: a model is promoted to
`production` only if it beats the per-memory baseline on validation AUC and its validation
ECE is within ECE_TOLERANCE, and it also has a lower validation log-loss than the current
production model (if there is one). Otherwise it is registered as `candidate`, with the reason.
"""

import base64
import datetime as dt
import json
import os
import tempfile
from pathlib import Path

import fsspec

from trainer import io, metrics
from trainer.experiments import ECE_TOLERANCE
from trainer.models.base import load_model, read_meta
from trainer.train import fit_and_score

# Name of the env var holding the secret resource name (not the key), e.g.
# projects/P/secrets/wandb-api-key/versions/latest
WANDB_SECRET_ENV = "WANDB_API_KEY_SECRET"  # noqa: S105 — a variable name, not a secret


def load_wandb_key_from_secret() -> None:
    """Set WANDB_API_KEY from Secret Manager if only the secret's name is given.

    Vertex jobs get the secret's resource name as a plain env var, never the key itself. The
    container's service account (reminisce-train) reads it with its own credentials.
    """
    name = os.environ.get(WANDB_SECRET_ENV)
    if os.environ.get("WANDB_API_KEY") or not name:
        return
    import google.auth
    from google.auth.transport.requests import AuthorizedSession

    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    response = AuthorizedSession(creds).get(
        f"https://secretmanager.googleapis.com/v1/{name}:access", timeout=30
    )
    response.raise_for_status()
    os.environ["WANDB_API_KEY"] = base64.b64decode(response.json()["payload"]["data"]).decode()


def simulate(
    inputs: str,
    out: str,
    generated: list[str],
    policies: list[str],
    seeds: list[int],
    n_sessions: int,
) -> dict:
    """Run the session simulator on an inputs bundle and write the dataset to `out`.

    `inputs` holds synthetic/ (family.json files) and ground_truth/, the same layout as the
    repo's data/ folder, so locally it can simply be `data`.
    """
    from simulator.__main__ import build_dataset

    base = io.download_dir(inputs)
    with tempfile.TemporaryDirectory() as tmp:
        manifest = build_dataset(
            Path(tmp),
            base / "synthetic",
            base / "ground_truth",
            generated,
            policies,
            seeds,
            n_sessions,
        )
        io.upload_dir(Path(tmp), out)
    return manifest


def evaluate(features: str, model_dir: str, out: str, models_root: str | None = None) -> dict:
    """Score a trained model on validation and check the promotion gate.

    The per-memory baseline is fitted on the same training families and scored on the same
    validation families, so the comparison is like for like. With `models_root`, the current
    production model (if any) is re-scored on these same validation rows too, so register
    compares the two models on one dataset even when the data version has changed. After such
    a change some of these rows may come from production's own training families
    (data.assign_splits moves cut points), which favours production.
    """
    from trainer.__main__ import load_features

    df, manifest = load_features(features)
    local = io.download_dir(model_dir)
    model, meta = load_model(local), read_meta(local)
    train, val = df["split"] == "train", df["split"] == "val"
    p = model.predict_proba(df[val])
    scores = metrics.evaluate(df.loc[val, "y"].to_numpy(), p)
    _, baseline, _ = fit_and_score(df, "per_memory", meta["feature_set"], None, 0, train, val)
    beats = scores["auc"] > baseline["auc"]
    calibrated = scores["ece"] <= ECE_TOLERANCE
    reasons = []
    if not beats:
        reasons.append(f"val AUC {scores['auc']:.3f} <= per-memory {baseline['auc']:.3f}")
    if not calibrated:
        reasons.append(f"val ECE {scores['ece']:.3f} > {ECE_TOLERANCE}")
    report = {
        "model_version": meta["model_version"],
        "data_version": manifest["data_version"],
        "val": scores,
        "per_memory_val": baseline,
        "production_val": _score_production(models_root, df[val]) if models_root else None,
        "gate": {
            "passed": beats and calibrated,
            "beats_per_memory_auc": beats,
            "ece_within_tolerance": calibrated,
            "ece_tolerance": ECE_TOLERANCE,
            "reasons": reasons,
        },
    }
    _write_json(out, "evaluation.json", report)
    return report


def register(model_dir: str, evaluation: str, models_root: str) -> dict:
    """Copy the model to <models_root>/<version>/ and set its registry alias.

    `production` if the evaluation gate passed and the model beats the current production
    model (<models_root>/production.json, which recall-service loads through MODEL_URI) on
    validation log-loss; production.json is then pointed at it. Else `candidate`. With W&B
    online, the same alias is added to the run's model artifact (the W&B Model Registry).
    """
    report = json.loads(io.read_text(evaluation, "evaluation.json"))
    local = io.download_dir(model_dir)
    meta = read_meta(local)
    reasons = list(report["gate"]["reasons"])
    if report["gate"]["passed"]:
        reasons += _worse_than_production(models_root, report)
    alias = "production" if report["gate"]["passed"] and not reasons else "candidate"
    version = meta["model_version"]
    dest = io.join(models_root, version)
    registration = {
        "model_version": version,
        "model_uri": dest,
        "alias": alias,
        "reasons": reasons,
        "registered_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        **_wandb_alias(meta, alias),
        "evaluation": report,
    }
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "model"
        io.upload_dir(local, str(copy))
        meta_path = copy / "meta.json"
        meta_path.write_text(
            json.dumps(
                {
                    **json.loads(meta_path.read_text()),
                    "registry_alias": alias,
                    "registry_version": registration["registry_version"],
                    "wandb_artifact": registration["wandb_artifact"],
                },
                indent=2,
            )
        )
        (copy / "registration.json").write_text(json.dumps(registration, indent=2))
        io.upload_dir(copy, dest)
    if alias == "production":
        _write_json(models_root, "production.json", registration)
    return registration


def _score_production(models_root: str, val_rows) -> dict | None:
    """The current production model's validation metrics on `val_rows` (None if no production)."""
    path = io.join(models_root, "production.json")
    if not fsspec.core.url_to_fs(path)[0].exists(path):
        return None
    prod = json.loads(io.read_text(models_root, "production.json"))
    p = load_model(io.download_dir(prod["model_uri"])).predict_proba(val_rows)
    scores = metrics.evaluate(val_rows["y"].to_numpy(), p)
    return {"model_version": prod["model_version"], **scores}


def _worse_than_production(models_root: str, report: dict) -> list[str]:
    """A reason not to promote if the current production model has a lower val log-loss.

    No production.json yet means nothing to beat (empty list). Uses production re-scored on
    this run's validation rows (evaluate with models_root); an evaluation without it falls back
    to the log-loss recorded when production was registered, which is only comparable while
    the data version is unchanged.
    """
    log_loss = report["val"]["log_loss"]
    same_data = report.get("production_val")
    if same_data:
        prod_version, prod_loss = same_data["model_version"], same_data["log_loss"]
    else:
        path = io.join(models_root, "production.json")
        if not fsspec.core.url_to_fs(path)[0].exists(path):
            return []
        prod = json.loads(io.read_text(models_root, "production.json"))
        prod_version, prod_loss = prod["model_version"], prod["evaluation"]["val"]["log_loss"]
    if log_loss < prod_loss:
        return []
    return [f"val log-loss {log_loss:.4f} >= production {prod_version} {prod_loss:.4f}"]


def _wandb_alias(meta: dict, alias: str) -> dict:
    """Add `alias` to the model artifact the training run logged.

    Returns the artifact's full name and its registry version (e.g. "v18"). Both are None
    when W&B is offline (CI, mock runs): the alias then lives only in registration.json and
    meta.json.
    """
    from trainer import tracking

    if tracking.mode() != "online" or not meta.get("wandb_run_id"):
        return {"wandb_artifact": None, "registry_version": None}
    import wandb

    api = wandb.Api()
    entity = os.environ.get("WANDB_ENTITY") or api.default_entity
    run = api.run(f"{entity}/{tracking.PROJECT}/{meta['wandb_run_id']}")
    artifact = next(a for a in run.logged_artifacts() if a.type == "model")
    if alias not in artifact.aliases:
        artifact.aliases.append(alias)
        artifact.save()
    return {
        "wandb_artifact": f"{entity}/{tracking.PROJECT}/{artifact.name}",
        "registry_version": artifact.version,
    }


def _write_json(base: str, name: str, data: dict) -> None:
    """Write one JSON file under a local directory or gs:// prefix."""
    path = io.join(base, name)
    if not io.is_remote(base):
        Path(base).mkdir(parents=True, exist_ok=True)
    with fsspec.open(path, "w") as f:
        f.write(json.dumps(data, indent=2, default=str))
