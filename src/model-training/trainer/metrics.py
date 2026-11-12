"""Model quality metrics: AUC, log-loss, Brier score, expected calibration error, reliability."""

import numpy as np
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score

ECE_BINS = 10


def reliability(y: np.ndarray, p: np.ndarray, bins: int = ECE_BINS) -> list[dict]:
    """Per equal-width probability bin: mean prediction, observed rate, count."""
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges[1:-1]), 0, bins - 1)
    out = []
    for b in range(bins):
        mask = idx == b
        if mask.any():
            out.append(
                {
                    "bin": b,
                    "mean_p": float(p[mask].mean()),
                    "rate": float(y[mask].mean()),
                    "n": int(mask.sum()),
                }
            )
    return out


def ece(y: np.ndarray, p: np.ndarray, bins: int = ECE_BINS) -> float:
    """Expected calibration error: count-weighted mean |predicted - observed| over bins."""
    rows = reliability(y, p, bins)
    n = sum(r["n"] for r in rows)
    return float(sum(r["n"] * abs(r["mean_p"] - r["rate"]) for r in rows) / n)


def evaluate(y: np.ndarray, p: np.ndarray) -> dict[str, float]:
    """All scalar metrics for one set of predictions."""
    y = np.asarray(y, int)
    p = np.clip(np.asarray(p, float), 1e-4, 1 - 1e-4)
    return {
        "auc": float(roc_auc_score(y, p)) if len(set(y)) > 1 else float("nan"),
        "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "brier": float(brier_score_loss(y, p)),
        "ece": ece(y, p),
        "n": int(len(y)),
        "base_rate": float(y.mean()),
    }
