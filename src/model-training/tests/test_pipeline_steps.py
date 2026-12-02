"""Pipeline steps: evaluate checks the gate; register promotes only when the gate passes."""

import json
import os

import pandas as pd
import pytest

from trainer import pipeline_steps, train


@pytest.fixture
def trained(tmp_path, toy_rows):
    """Featurized toy rows on disk and one logistic model trained on them (W&B offline)."""
    rows = toy_rows.assign(memory_id=[f"m{i % 40}" for i in range(len(toy_rows))])
    features = tmp_path / "features"
    features.mkdir()
    rows.to_parquet(features / "features.parquet", index=False)
    (features / "manifest.json").write_text(json.dumps({"data_version": "toy-1"}))
    train.run(rows, "toy-1", "logistic", out=str(tmp_path / "model"))
    return features, tmp_path / "model"


def test_register_follows_the_gate(tmp_path, trained):
    features, model = trained
    report = pipeline_steps.evaluate(str(features), str(model), str(tmp_path / "eval"))
    assert {"auc", "ece", "log_loss"} <= set(report["val"])
    reg = pipeline_steps.register(str(model), str(tmp_path / "eval"), str(tmp_path / "reg"))
    passed = report["gate"]["passed"]
    assert reg["alias"] == ("production" if passed else "candidate")
    assert (tmp_path / "reg" / "production.json").exists() == passed
    copied = tmp_path / "reg" / reg["model_version"]
    meta = json.loads((copied / "meta.json").read_text())
    assert meta["registry_alias"] == reg["alias"]
    assert reg["wandb_artifact"] is None  # offline: alias only in the files
    assert meta["registry_version"] is None


def test_failed_gate_registers_candidate_with_reason(tmp_path, trained, monkeypatch):
    features, model = trained
    monkeypatch.setattr(pipeline_steps, "ECE_TOLERANCE", -1.0)  # nothing can pass
    report = pipeline_steps.evaluate(str(features), str(model), str(tmp_path / "eval"))
    assert not report["gate"]["passed"] and "ECE" in report["gate"]["reasons"][-1]
    reg = pipeline_steps.register(str(model), str(tmp_path / "eval"), str(tmp_path / "reg"))
    assert reg["alias"] == "candidate" and reg["reasons"]
    assert not (tmp_path / "reg" / "production.json").exists()


def _passing_eval(tmp_path, features, model, monkeypatch):
    """Evaluate with a gate every model passes, so only the production comparison decides."""
    monkeypatch.setattr(pipeline_steps, "ECE_TOLERANCE", 1.0)
    report = pipeline_steps.evaluate(str(features), str(model), str(tmp_path / "eval"))
    report["gate"].update(passed=True, reasons=[])
    (tmp_path / "eval" / "evaluation.json").write_text(json.dumps(report))
    return report


def _production(root, log_loss):
    root.mkdir(parents=True, exist_ok=True)
    prod = {"model_version": "old", "evaluation": {"val": {"log_loss": log_loss}}}
    (root / "production.json").write_text(json.dumps(prod))


def test_register_keeps_a_better_production_model(tmp_path, trained, monkeypatch):
    features, model = trained
    report = _passing_eval(tmp_path, features, model, monkeypatch)
    root = tmp_path / "reg"
    _production(root, report["val"]["log_loss"] - 0.01)  # current production is better
    reg = pipeline_steps.register(str(model), str(tmp_path / "eval"), str(root))
    assert reg["alias"] == "candidate"
    assert "log-loss" in reg["reasons"][-1]
    assert json.loads((root / "production.json").read_text())["model_version"] == "old"


def test_register_promotes_when_it_beats_production(tmp_path, trained, monkeypatch):
    features, model = trained
    report = _passing_eval(tmp_path, features, model, monkeypatch)
    root = tmp_path / "reg"
    _production(root, report["val"]["log_loss"] + 0.01)
    reg = pipeline_steps.register(str(model), str(tmp_path / "eval"), str(root))
    assert reg["alias"] == "production" and reg["reasons"] == []
    prod = json.loads((root / "production.json").read_text())
    assert prod["model_version"] == reg["model_version"]


def test_secret_is_not_fetched_when_key_or_name_missing(monkeypatch):
    monkeypatch.delenv(pipeline_steps.WANDB_SECRET_ENV, raising=False)
    monkeypatch.delenv("WANDB_API_KEY", raising=False)
    pipeline_steps.load_wandb_key_from_secret()  # no secret name: does nothing, no network
    assert "WANDB_API_KEY" not in os.environ


def test_production_is_rescored_on_the_new_validation_rows(tmp_path, trained, monkeypatch):
    """A production model's recorded log-loss (from older data) is ignored: both models are
    scored on this run's validation rows, so the comparison is on one dataset."""
    features, model = trained
    monkeypatch.setattr(pipeline_steps, "ECE_TOLERANCE", 1.0)
    root = tmp_path / "reg"
    # register a weak "production" model (constant rate) with a flattering recorded log-loss
    rows = pd.read_parquet(features / "features.parquet")
    train.run(rows, "toy-1", "constant", out=str(tmp_path / "old"))
    root.mkdir()
    prod = {
        "model_version": "old",
        "model_uri": str(tmp_path / "old"),
        "evaluation": {"val": {"log_loss": 0.0001}},
    }
    (root / "production.json").write_text(json.dumps(prod))

    report = pipeline_steps.evaluate(str(features), str(model), str(tmp_path / "eval"), str(root))
    rescored = report["production_val"]
    assert rescored["model_version"] == "old" and rescored["log_loss"] > 0.01
    blocked = bool(pipeline_steps._worse_than_production(str(root), report))
    assert blocked == (report["val"]["log_loss"] >= rescored["log_loss"])
    # without the re-score, the flattering recorded number would have blocked promotion
    assert pipeline_steps._worse_than_production(str(root), {**report, "production_val": None})
