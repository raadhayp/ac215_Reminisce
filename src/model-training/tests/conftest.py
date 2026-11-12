"""Model-training fixtures. W&B is always offline in tests (no account, no network)."""

import os

import numpy as np
import pandas as pd
import pytest

from reminisce_common.features import ALL_FEATURES

os.environ["WANDB_MODE"] = "offline"
os.environ.pop("WANDB_API_KEY", None)
os.environ.setdefault("WANDB_SILENT", "true")


@pytest.fixture(autouse=True)
def _wandb_dir(tmp_path, monkeypatch):
    """Keep offline run files out of the repo."""
    monkeypatch.setenv("WANDB_DIR", str(tmp_path))


@pytest.fixture
def toy_rows():
    """Feature rows generated from a known half-life model, split across 6 families."""
    rng = np.random.default_rng(0)
    n = 3000
    df = pd.DataFrame({f: rng.normal(0, 1, n) for f in ALL_FEATURES})
    df["bias"] = 1.0
    df["sqrt_unaided"] = rng.uniform(0, 3, n)
    df["sqrt_missed"] = rng.uniform(0, 2, n)
    df["sqrt_hinted"] = rng.uniform(0, 2, n)
    df["delta_days"] = rng.uniform(0.5, 30, n)
    df["log_delta_days"] = np.log1p(df["delta_days"])
    # True model: unaided successes lengthen the half-life, misses shorten it.
    log2_h = 2.5 + 0.8 * df["sqrt_unaided"] - 0.9 * df["sqrt_missed"]
    p = 2.0 ** (-df["delta_days"] / 2.0**log2_h)
    df["y"] = (rng.uniform(size=n) < p).astype(int)
    df["true_p"] = p
    df["family_id"] = [f"fam-{i % 6}" for i in range(n)]
    df["split"] = df["family_id"].map(
        {
            "fam-0": "train",
            "fam-1": "train",
            "fam-2": "train",
            "fam-3": "train",
            "fam-4": "val",
            "fam-5": "test",
        }
    )
    return df
