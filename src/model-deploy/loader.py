"""Find and load the recall model the service should serve.

Two sources, in order:
1. MODEL_URI: a model directory, local (`/models/release/recall`, the docker compose default)
   or in our bucket (`gs://<bucket>/models/recall/<version>/`). This is what Cloud Run and
   docker compose use.
2. Otherwise the W&B Model Registry: artifact RECALL_ARTIFACT (e.g. `recall-logistic`) at alias
   RECALL_MODEL_ALIAS (default `production`) in WANDB_ENTITY/WANDB_PROJECT.

Either way the directory holds what the trainer saved (`meta.json` + the family's files), and
`trainer.models.base.load_model` reads it, so every model family the trainer can train can be
served without serving-side code per family.
"""

import json
import tempfile
from dataclasses import dataclass
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from trainer.io import download_dir
from trainer.models.base import RecallModel, load_model


class RecallSettings(BaseSettings):
    """recall-service configuration, one field per environment variable."""

    model_config = SettingsConfigDict(extra="ignore", protected_namespaces=())

    model_uri: str = ""
    recall_artifact: str = "recall-logistic"
    recall_model_alias: str = "production"
    wandb_entity: str = ""
    wandb_project: str = "reminisce-recall"
    log_dir: Path | None = None
    log_level: str = "INFO"


@dataclass
class LoadedModel:
    """A model ready to predict, plus what /model reports about it."""

    model: RecallModel
    meta: dict
    source: str  # "uri" or "wandb"
    registry_alias: str | None
    registry_version: str | None

    @property
    def version(self) -> str:
        return self.meta.get("model_version") or self.meta["family"]


def _from_wandb(settings: RecallSettings) -> tuple[Path, str, str]:
    """Download the registered artifact at the configured alias; returns (dir, alias, version)."""
    import wandb  # only needed on this path; MODEL_URI deployments never touch W&B

    if not settings.wandb_entity:
        raise RuntimeError("set MODEL_URI, or WANDB_ENTITY (+ WANDB_API_KEY) to load from W&B")
    name = f"{settings.wandb_entity}/{settings.wandb_project}/{settings.recall_artifact}"
    artifact = wandb.Api().artifact(f"{name}:{settings.recall_model_alias}", type="model")
    local = artifact.download(root=tempfile.mkdtemp(prefix="recall-model-"))
    return Path(local), settings.recall_model_alias, artifact.version


def load(settings: RecallSettings) -> LoadedModel:
    """Load the model from MODEL_URI if set, else from the W&B registry alias."""
    if settings.model_uri:
        path = download_dir(settings.model_uri)
        meta = json.loads((path / "meta.json").read_text())
        alias, version, source = meta.get("registry_alias"), meta.get("registry_version"), "uri"
    else:
        path, alias, version = _from_wandb(settings)
        meta = json.loads((path / "meta.json").read_text())
        source = "wandb"
    return LoadedModel(load_model(path), meta, source, alias, version)
