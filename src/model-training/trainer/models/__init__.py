"""Recall model families, by name. All share the interface in trainer.models.base."""

from trainer.models.baselines import ConstantRate, PerMemoryRate
from trainer.models.hlr import HalfLifeRegression
from trainer.models.tabular import MLP, LightGBM, Logistic

FAMILIES = {
    "constant": ConstantRate,
    "per_memory": PerMemoryRate,
    "logistic": Logistic,
    "lightgbm": LightGBM,
    "mlp": MLP,
    "hlr": HalfLifeRegression,
}
# Tie-break order for model selection: simpler, more interpretable first.
SIMPLICITY = ("constant", "per_memory", "hlr", "logistic", "mlp", "lightgbm")


def make_model(family: str, features: list[str], params: dict | None = None, seed: int = 0):
    """Build an unfitted model of one family with its hyperparameters."""
    params = dict(params or {})
    if family in ("logistic", "mlp", "lightgbm"):
        return FAMILIES[family](features, seed=seed, **params)
    return FAMILIES[family](features, **params)
