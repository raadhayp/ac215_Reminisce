"""Simulated dataset -> features -> offline W&B training run -> saved model."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from reminisce_common.features import ALL_FEATURES
from simulator.__main__ import build_dataset
from trainer import data, train
from trainer.models.base import load_model, read_meta

REPO = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def dataset(tmp_path_factory):
    out = tmp_path_factory.mktemp("sim")
    build_dataset(
        out, REPO / "data" / "synthetic", REPO / "data" / "ground_truth", [], ["baseline"], [1], 8
    )
    return data.load_dataset(str(out))


def test_features_use_only_earlier_cues(dataset):
    df = data.featurize(dataset)
    assert set(ALL_FEATURES) <= set(df.columns)
    first = df.sort_values("day").groupby(["family_id", "memory_id"]).head(1)
    assert (first["sqrt_unaided"] == 0).all() and (first["sqrt_missed"] == 0).all()
    assert set(df["y"]) <= {0, 1}


def test_splits_are_by_family_and_stable():
    fams = pd.DataFrame(
        {
            "family_id": [f"gen-{i:03d}" for i in range(20)],
            "forgetting_rule": ["exponential", "power_law"] * 10,
        }
    )
    a, b = data.assign_splits(fams), data.assign_splits(fams.sample(frac=1, random_state=4))
    assert a == b
    for rule, g in fams.groupby("forgetting_rule"):
        assert {a[f] for f in g.family_id} == {"train", "val", "test"}, rule


def test_train_run_saves_a_loadable_model(dataset, tmp_path):
    df = data.featurize(dataset)
    df["split"] = np.where(df["family_id"] == "fam-russo", "val", "train")
    result = train.run(
        df,
        "sim-test",
        "hlr",
        "full",
        {"alpha": 0.01, "l2": 1e-3},
        out=str(tmp_path / "model"),
        name="test-hlr",
    )
    assert 0 <= result["metrics"]["auc"] <= 1
    meta = read_meta(tmp_path / "model")
    assert meta["data_version"] == "sim-test" and meta["family"] == "hlr"
    assert meta["wandb_run_url"] is None  # offline in tests
    model = load_model(tmp_path / "model")
    p = model.predict_proba(df.head(3))
    assert len(p) == 3
