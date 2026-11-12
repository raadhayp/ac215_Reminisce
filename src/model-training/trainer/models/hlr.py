"""Half-life regression (Settles & Meeder, 2016, Duolingo), in numpy.

Model, for one cue with features x and delta = days since the memory was last cued:

    h = 2 ** (theta . x)          predicted half-life in days
    p = 2 ** (-delta / h)         predicted probability of unaided recall

So p = 0.5 when delta equals the half-life, and memories with a longer half-life fade
slower. theta . x is the log2 half-life; each weight says how a feature stretches or
shrinks it (weight 1 doubles the half-life per unit of the feature).

Loss over n training cues (y = 1 if recalled unaided):

    L = (1/n) sum (p - y)^2
      + alpha * (1/n) sum (log2 h - log2 h_hat)^2
      + lam * ||theta||^2

h_hat is the half-life implied by the label, h_hat = -delta / log2(p_hat) with p_hat = y
clipped to [0.0001, 0.9999] and h_hat clipped to [15 minutes, 274 days], as in the paper.

Gradient (d = theta . x, so h = 2^d and log p = -ln2 * delta * 2^-d):

    dp/dtheta = p * ln2^2 * (delta / h) * x
    dL/dtheta = (1/n) sum [2 (p - y) dp/dtheta + 2 alpha (d - log2 h_hat) x] + 2 lam theta

We minimise L with scipy's L-BFGS, giving it this exact gradient (a finite-difference test
checks it). Features are standardised first, so the L2 penalty treats them evenly.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from trainer.models.base import Standardizer

LN2 = np.log(2.0)
MIN_HALF_LIFE = 15.0 / (24 * 60)  # 15 minutes, in days
MAX_HALF_LIFE = 274.0  # days
P_CLIP = (1e-4, 1 - 1e-4)


def implied_log2_half_life(y: np.ndarray, delta: np.ndarray) -> np.ndarray:
    """log2 of the half-life a single outcome implies (Settles & Meeder's h_hat)."""
    p_hat = np.clip(y.astype(float), *P_CLIP)
    h_hat = np.clip(-delta / np.log2(p_hat), MIN_HALF_LIFE, MAX_HALF_LIFE)
    return np.log2(h_hat)


def loss_and_grad(
    theta: np.ndarray,
    x: np.ndarray,
    delta: np.ndarray,
    y: np.ndarray,
    log2_h_hat: np.ndarray,
    alpha: float,
    lam: float,
) -> tuple[float, np.ndarray]:
    """The HLR loss L(theta) and its gradient, exactly as in the module docstring."""
    n = len(y)
    d = np.clip(x @ theta, -20, 20)  # log2 half-life; clip keeps 2**d finite
    h = 2.0**d
    p = 2.0 ** (-delta / h)
    err = p - y
    hl_err = d - log2_h_hat
    loss = np.mean(err**2) + alpha * np.mean(hl_err**2) + lam * theta @ theta
    dp = p * LN2**2 * (delta / h)  # dp/dd for each row
    grad = (2 * (err * dp) @ x + 2 * alpha * hl_err @ x) / n + 2 * lam * theta
    return float(loss), grad


class HalfLifeRegression:
    """p = 2^(-delta/h), h = 2^(theta . x). Fit with L-BFGS on the loss above."""

    family = "hlr"

    def __init__(self, features: list[str], alpha: float = 0.01, l2: float = 1e-3):
        self.features = list(features)
        self.alpha = alpha
        self.l2 = l2
        self.theta: np.ndarray | None = None
        self.scaler = Standardizer(skip=("bias",))

    def _x(self, df: pd.DataFrame) -> np.ndarray:
        return self.scaler.transform(df[self.features].to_numpy(float), self.features)

    def fit(self, df: pd.DataFrame, y: np.ndarray) -> "HalfLifeRegression":
        """Fit theta on rows of features (plus delta_days) and 0/1 unaided-recall labels."""
        self.scaler.fit(df[self.features].to_numpy(float), self.features)
        x, delta, y = self._x(df), df["delta_days"].to_numpy(float), np.asarray(y, float)
        target = implied_log2_half_life(y, delta)
        theta0 = np.zeros(x.shape[1])
        if "bias" in self.features:
            theta0[self.features.index("bias")] = float(np.median(target))
        result = minimize(
            loss_and_grad,
            theta0,
            args=(x, delta, y, target, self.alpha, self.l2),
            jac=True,
            method="L-BFGS-B",
            options={"maxiter": 500},
        )
        self.theta = result.x
        return self

    def half_life(self, df: pd.DataFrame) -> np.ndarray:
        """Predicted half-life in days for each row."""
        return 2.0 ** np.clip(self._x(df) @ self.theta, -20, 20)

    def predict_proba(self, df: pd.DataFrame) -> np.ndarray:
        """Predicted probability of unaided recall for each row."""
        p = 2.0 ** (-df["delta_days"].to_numpy(float) / self.half_life(df))
        return np.clip(p, *P_CLIP)

    def weights(self) -> dict[str, float]:
        """Feature -> weight on the log2 half-life (standardised features)."""
        return dict(zip(self.features, self.theta.tolist(), strict=True))

    def params(self) -> dict:
        """Hyperparameters, for logging."""
        return {"alpha": self.alpha, "l2": self.l2}

    def save(self, path: Path) -> None:
        """Write weights and scaler as JSON."""
        path.mkdir(parents=True, exist_ok=True)
        (path / "hlr.json").write_text(
            json.dumps(
                {
                    "features": self.features,
                    **self.params(),
                    "theta": self.theta.tolist(),
                    "scaler": self.scaler.to_dict(),
                },
                indent=2,
            )
        )

    @classmethod
    def load(cls, path: Path) -> "HalfLifeRegression":
        """Read a model written by save()."""
        data = json.loads((path / "hlr.json").read_text())
        model = cls(data["features"], data["alpha"], data["l2"])
        model.theta = np.array(data["theta"])
        model.scaler = Standardizer.from_dict(data["scaler"])
        return model
