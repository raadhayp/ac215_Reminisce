"""What every recall model shares: the interface, feature scaling, and save/load by family.

Every model family implements the same methods, so the trainer, the evaluator and the serving
code treat them identically; load_model(dir) picks the family from meta.json:

    model.fit(df, y)            df has the feature columns and delta_days; y is 0/1
    model.predict_proba(df)     probability of unaided recall, one per row
    model.params()              hyperparameters, for logging
    model.save(dir)             writes its files plus meta.json
    load_model(dir)             reads meta.json and calls the right family's load()
"""

import json
from pathlib import Path
from typing import Protocol

import numpy as np
import pandas as pd


class RecallModel(Protocol):
    """The interface every model family implements."""

    family: str
    features: list[str]

    def fit(self, df: pd.DataFrame, y: np.ndarray) -> "RecallModel": ...
    def predict_proba(self, df: pd.DataFrame) -> np.ndarray: ...
    def params(self) -> dict: ...
    def save(self, path: Path) -> None: ...


class Standardizer:
    """Subtract the training mean and divide by the training std, column by column.

    Columns named in `skip` (the bias) and constant columns are left unchanged.
    """

    def __init__(self, skip: tuple[str, ...] = ()):
        self.skip = skip
        self.mean: dict[str, float] = {}
        self.std: dict[str, float] = {}

    def fit(self, x: np.ndarray, names: list[str]) -> "Standardizer":
        """Learn per-column mean and std from training rows."""
        for i, name in enumerate(names):
            sd = float(x[:, i].std())
            keep = name in self.skip or sd < 1e-9
            self.mean[name] = 0.0 if keep else float(x[:, i].mean())
            self.std[name] = 1.0 if keep else sd
        return self

    def transform(self, x: np.ndarray, names: list[str]) -> np.ndarray:
        """Scale rows with the learned statistics."""
        mean = np.array([self.mean[n] for n in names])
        std = np.array([self.std[n] for n in names])
        return (x - mean) / std

    def to_dict(self) -> dict:
        return {"skip": list(self.skip), "mean": self.mean, "std": self.std}

    @classmethod
    def from_dict(cls, data: dict) -> "Standardizer":
        s = cls(tuple(data["skip"]))
        s.mean, s.std = data["mean"], data["std"]
        return s


def save_model(model: RecallModel, path: Path, extra: dict | None = None) -> None:
    """Save a model plus meta.json (family, features, params and any extra metadata)."""
    path = Path(path)
    model.save(path)
    meta = {"family": model.family, "features": model.features, "params": model.params()}
    (path / "meta.json").write_text(json.dumps({**meta, **(extra or {})}, indent=2, default=str))


def load_model(path: Path) -> RecallModel:
    """Load any saved model by the family recorded in its meta.json."""
    from trainer.models import FAMILIES

    path = Path(path)
    meta = json.loads((path / "meta.json").read_text())
    return FAMILIES[meta["family"]].load(path)


def read_meta(path: Path) -> dict:
    return json.loads((Path(path) / "meta.json").read_text())
