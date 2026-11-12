"""Fixtures: tiny models trained on random rows, saved the way the trainer saves them."""

import importlib

import numpy as np
import pandas as pd
import pytest

from reminisce_common.features import ALL_FEATURES, DELTA
from trainer.models import make_model
from trainer.models.base import save_model


def rows(n: int = 200, seed: int = 0) -> tuple[pd.DataFrame, np.ndarray]:
    """Random feature rows and labels that depend on the counts and the delay."""
    rng = np.random.default_rng(seed)
    df = pd.DataFrame({f: rng.random(n) for f in ALL_FEATURES})
    df["bias"] = 1.0
    df[DELTA] = rng.uniform(0.5, 30, n)
    df["log_delta_days"] = np.log1p(df[DELTA])
    y = (df["sqrt_unaided"] - df["log_delta_days"] / 4 + rng.normal(0, 0.2, n) > 0).astype(int)
    return df, y.to_numpy()


def saved_model(tmp_path, family: str):
    df, y = rows()
    model = make_model(family, list(ALL_FEATURES)).fit(df, y)
    path = tmp_path / family
    save_model(
        model,
        path,
        {
            "model_version": f"{family}-test",
            "data_version": "sim-test",
            "metrics": {"test/auc": 0.7},
            "registry_alias": "production",
        },
    )
    return path


def app_client(monkeypatch, path):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("MODEL_URI", str(path))
    import main

    importlib.reload(main)
    return TestClient(main.app)


@pytest.fixture
def client(tmp_path, monkeypatch):
    with app_client(monkeypatch, saved_model(tmp_path, "logistic")) as c:
        yield c


@pytest.fixture
def one_row() -> dict:
    df, _ = rows(1)
    return {k: float(v) for k, v in df.iloc[0].items()}
