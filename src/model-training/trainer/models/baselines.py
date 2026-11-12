"""The two simplest predictors, which every real model must beat.

- ConstantRate: everyone, every memory, every time: the training base rate.
- PerMemoryRate: this memory's own past unaided rate, smoothed towards the base rate:
      p = (unaided_so_far + a * base) / (cues_so_far + a)
  It needs no training data from the same person, so it works for held-out families.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

CLIP = (1e-4, 1 - 1e-4)


class ConstantRate:
    """Predicts the training base rate for every row."""

    family = "constant"

    def __init__(self, features: list[str] | None = None):
        self.features: list[str] = []
        self.rate = 0.5

    def fit(self, df: pd.DataFrame, y: np.ndarray) -> "ConstantRate":
        self.rate = float(np.mean(y))
        return self

    def predict_proba(self, df: pd.DataFrame) -> np.ndarray:
        return np.full(len(df), np.clip(self.rate, *CLIP))

    def params(self) -> dict:
        return {}

    def save(self, path: Path) -> None:
        path.mkdir(parents=True, exist_ok=True)
        (path / "constant.json").write_text(json.dumps({"rate": self.rate}))

    @classmethod
    def load(cls, path: Path) -> "ConstantRate":
        model = cls()
        model.rate = json.loads((path / "constant.json").read_text())["rate"]
        return model


class PerMemoryRate:
    """Smoothed historical unaided rate of the memory being cued."""

    family = "per_memory"

    def __init__(self, features: list[str] | None = None, prior_strength: float = 2.0):
        self.features = ["sqrt_unaided", "sqrt_hinted", "sqrt_missed"]
        self.prior_strength = prior_strength
        self.base = 0.5

    def fit(self, df: pd.DataFrame, y: np.ndarray) -> "PerMemoryRate":
        self.base = float(np.mean(y))
        return self

    def predict_proba(self, df: pd.DataFrame) -> np.ndarray:
        unaided = df["sqrt_unaided"].to_numpy(float) ** 2
        total = unaided + df["sqrt_hinted"].to_numpy(float) ** 2 + df["sqrt_missed"] ** 2
        p = (unaided + self.prior_strength * self.base) / (total + self.prior_strength)
        return np.clip(np.asarray(p, float), *CLIP)

    def params(self) -> dict:
        return {"prior_strength": self.prior_strength}

    def save(self, path: Path) -> None:
        path.mkdir(parents=True, exist_ok=True)
        (path / "per_memory.json").write_text(
            json.dumps({"base": self.base, "prior_strength": self.prior_strength})
        )

    @classmethod
    def load(cls, path: Path) -> "PerMemoryRate":
        data = json.loads((path / "per_memory.json").read_text())
        model = cls(prior_strength=data["prior_strength"])
        model.base = data["base"]
        return model
