"""Every model family: same interface, sensible output, save/load by meta.json."""

import numpy as np
import pytest

from reminisce_common.features import FEATURE_SETS
from trainer.models import FAMILIES, make_model
from trainer.models.base import load_model, read_meta, save_model


@pytest.mark.parametrize("family", sorted(FAMILIES))
def test_fit_predict_save_load(family, toy_rows, tmp_path):
    train = toy_rows[toy_rows.split == "train"]
    model = make_model(family, list(FEATURE_SETS["full"]), seed=0)
    model.fit(train, train["y"].to_numpy())
    p = model.predict_proba(toy_rows)
    assert p.shape == (len(toy_rows),) and ((p > 0) & (p < 1)).all()
    save_model(model, tmp_path / family, {"model_version": "v-test"})
    again = load_model(tmp_path / family)
    np.testing.assert_allclose(again.predict_proba(toy_rows), p, rtol=1e-6)
    meta = read_meta(tmp_path / family)
    assert meta["family"] == family and meta["model_version"] == "v-test"


def test_per_memory_rate_uses_the_memorys_own_history(toy_rows):
    model = make_model("per_memory", []).fit(toy_rows, np.full(len(toy_rows), 0.5))
    rows = toy_rows.head(2).copy()
    rows[["sqrt_unaided", "sqrt_hinted", "sqrt_missed"]] = [[3.0, 0.0, 0.0], [0.0, 0.0, 3.0]]
    good, bad = model.predict_proba(rows)
    assert good > 0.5 > bad
