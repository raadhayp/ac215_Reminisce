"""The pipeline compiles, has the five steps in order, and keeps secrets out of the spec."""

import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run  # noqa: E402


def compiled(tmp_path, monkeypatch, **env) -> dict:
    for key in ("GCP_PROJECT", "TRAINER_IMAGE", "WANDB_ENTITY", "WANDB_BASE_URL"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    sys.modules.pop("pipeline", None)  # settings are read at import (compile) time
    return yaml.safe_load(run.compile_to(tmp_path / "p.yaml").read_text())


def test_five_steps_in_order(tmp_path, monkeypatch):
    spec = compiled(tmp_path, monkeypatch)
    tasks = spec["root"]["dag"]["tasks"]
    assert set(tasks) == {"simulate", "featurize", "train", "evaluate", "register"}
    assert tasks["featurize"]["dependentTasks"] == ["simulate"]
    assert tasks["train"]["dependentTasks"] == ["featurize"]
    assert set(tasks["evaluate"]["dependentTasks"]) == {"featurize", "train"}
    assert set(tasks["register"]["dependentTasks"]) == {"evaluate", "train"}


def test_offline_without_project_and_no_key_ever(tmp_path, monkeypatch):
    text = yaml.safe_dump(compiled(tmp_path, monkeypatch))
    assert "WANDB_MODE" in text and "WANDB_API_KEY_SECRET" not in text
    online = yaml.safe_dump(compiled(tmp_path, monkeypatch, GCP_PROJECT="p", TRAINER_IMAGE="img:1"))
    assert "projects/p/secrets/wandb-api-key/versions/latest" in online
    assert "img:1" in online
    assert "WANDB_API_KEY\n" not in online  # only the secret's name, never a key value
