"""Standard tabular comparators on the same features: logistic regression, a small MLP, LightGBM.

They get log(1 + delta_days) as an extra column, since unlike HLR they have no built-in
forgetting curve. Logistic regression and the MLP see standardised features; trees don't
need scaling.
"""

import json
from pathlib import Path

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier

from trainer.models.base import Standardizer

DELTA_COLUMN = "log_delta_days"


def _columns(features: list[str]) -> list[str]:
    """The model's input columns: its features (minus the bias) plus log delta."""
    return [f for f in features if f != "bias"] + [DELTA_COLUMN]


class _Sklearn:
    """Shared fit/predict/save for the scikit-learn models (scaled inputs)."""

    family = ""

    def __init__(self, features: list[str], seed: int = 0, **params):
        self.features = list(features)
        self.seed = seed
        self.hyper = params
        self.columns = _columns(self.features)
        self.scaler = Standardizer()
        self.model = None

    def _build(self):
        raise NotImplementedError

    def _x(self, df: pd.DataFrame) -> np.ndarray:
        return self.scaler.transform(df[self.columns].to_numpy(float), self.columns)

    def fit(self, df: pd.DataFrame, y: np.ndarray):
        """Scale, then fit the scikit-learn estimator."""
        self.scaler.fit(df[self.columns].to_numpy(float), self.columns)
        self.model = self._build().fit(self._x(df), np.asarray(y, int))
        return self

    def predict_proba(self, df: pd.DataFrame) -> np.ndarray:
        """Probability of the positive class (unaided recall)."""
        return np.clip(self.model.predict_proba(self._x(df))[:, 1], 1e-4, 1 - 1e-4)

    def params(self) -> dict:
        return {**self.hyper, "seed": self.seed}

    def save(self, path: Path) -> None:
        """joblib for the estimator (our own files only), JSON for the scaler."""
        path.mkdir(parents=True, exist_ok=True)
        joblib.dump(self.model, path / "model.joblib")
        (path / "scaler.json").write_text(json.dumps(self.scaler.to_dict()))
        (path / "sk.json").write_text(json.dumps({"features": self.features, **self.params()}))

    @classmethod
    def load(cls, path: Path):
        data = json.loads((path / "sk.json").read_text())
        features, seed = data.pop("features"), data.pop("seed")
        model = cls(features, seed, **data)
        # Trusted input only: model files come from our private bucket or W&B project, and
        # loading a joblib file runs code, so anyone with write access there can run code here.
        model.model = joblib.load(path / "model.joblib")
        model.scaler = Standardizer.from_dict(json.loads((path / "scaler.json").read_text()))
        return model


class Logistic(_Sklearn):
    """L2-regularised logistic regression; C is the inverse regularisation strength."""

    family = "logistic"

    def __init__(self, features: list[str], seed: int = 0, C: float = 1.0):  # noqa: N803
        super().__init__(features, seed, C=C)

    def _build(self):
        return LogisticRegression(C=self.hyper["C"], max_iter=2000)

    def weights(self) -> dict[str, float]:
        """Feature -> coefficient on the log-odds (standardised features)."""
        return dict(zip(self.columns, self.model.coef_[0].tolist(), strict=True))


class MLP(_Sklearn):
    """A small feed-forward network (1-2 hidden layers), early stopping on 10% of train.

    sklearn holds out a random 10% of training rows (not by family), so related rows on both
    sides can make it stop late; validation and test families are never touched.
    """

    family = "mlp"

    def __init__(self, features: list[str], seed: int = 0, hidden=(32,), alpha: float = 1e-3):
        super().__init__(features, seed, hidden=list(hidden), alpha=alpha)

    def _build(self):
        return MLPClassifier(
            hidden_layer_sizes=tuple(self.hyper["hidden"]),
            alpha=self.hyper["alpha"],
            early_stopping=True,
            max_iter=300,
            random_state=self.seed,
        )


class LightGBM:
    """Gradient-boosted trees (LightGBM), unscaled inputs."""

    family = "lightgbm"

    def __init__(
        self,
        features: list[str],
        seed: int = 0,
        num_leaves: int = 15,
        learning_rate: float = 0.05,
        n_estimators: int = 300,
    ):
        self.features = list(features)
        self.columns = _columns(self.features)
        self.seed = seed
        self.hyper = {
            "num_leaves": num_leaves,
            "learning_rate": learning_rate,
            "n_estimators": n_estimators,
        }
        self.booster: lgb.Booster | None = None

    def fit(self, df: pd.DataFrame, y: np.ndarray) -> "LightGBM":
        """Fit a binary classifier with fixed seed and quiet logs."""
        clf = lgb.LGBMClassifier(**self.hyper, random_state=self.seed, verbose=-1)
        clf.fit(df[self.columns].to_numpy(float), np.asarray(y, int))
        self.booster = clf.booster_
        return self

    def predict_proba(self, df: pd.DataFrame) -> np.ndarray:
        return np.clip(self.booster.predict(df[self.columns].to_numpy(float)), 1e-4, 1 - 1e-4)

    def weights(self) -> dict[str, float]:
        """Feature -> total gain (importance, not a signed weight)."""
        gains = self.booster.feature_importance(importance_type="gain")
        return dict(zip(self.columns, gains.tolist(), strict=True))

    def params(self) -> dict:
        return {**self.hyper, "seed": self.seed}

    def save(self, path: Path) -> None:
        path.mkdir(parents=True, exist_ok=True)
        self.booster.save_model(str(path / "lightgbm.txt"))
        (path / "lgb.json").write_text(json.dumps({"features": self.features, **self.params()}))

    @classmethod
    def load(cls, path: Path) -> "LightGBM":
        data = json.loads((path / "lgb.json").read_text())
        features = data.pop("features")
        model = cls(features, **data)
        model.booster = lgb.Booster(model_file=str(path / "lightgbm.txt"))
        return model
