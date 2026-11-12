"""Pipeline steps: evaluate checks the gate; register promotes only when the gate passes."""

import json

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


def test_secret_is_not_fetched_when_key_or_name_missing(monkeypatch):
    monkeypatch.delenv(pipeline_steps.WANDB_SECRET_ENV, raising=False)
    monkeypatch.delenv("WANDB_API_KEY", raising=False)
    pipeline_steps.load_wandb_key_from_secret()  # no secret name: does nothing, no network
    assert "WANDB_API_KEY" not in __import__("os").environ
