"""Half-life regression: exact gradient, recovers known effects, save/load round trip."""

import numpy as np
import pytest

from trainer.models.hlr import HalfLifeRegression, implied_log2_half_life, loss_and_grad


def test_gradient_matches_finite_differences():
    rng = np.random.default_rng(1)
    x = np.column_stack([np.ones(50), rng.normal(size=(50, 3))])
    delta = rng.uniform(0.5, 20, 50)
    y = rng.integers(0, 2, 50).astype(float)
    target = implied_log2_half_life(y, delta)
    theta = rng.normal(0, 0.5, 4) + np.array([3.0, 0, 0, 0])
    _, grad = loss_and_grad(theta, x, delta, y, target, alpha=0.05, lam=0.01)
    eps = 1e-6
    numeric = np.array(
        [
            (
                loss_and_grad(theta + eps * e, x, delta, y, target, 0.05, 0.01)[0]
                - loss_and_grad(theta - eps * e, x, delta, y, target, 0.05, 0.01)[0]
            )
            / (2 * eps)
            for e in np.eye(4)
        ]
    )
    np.testing.assert_allclose(grad, numeric, rtol=1e-4, atol=1e-8)


def test_recovers_the_sign_of_known_effects(toy_rows):
    feats = ["bias", "sqrt_unaided", "sqrt_hinted", "sqrt_missed"]
    train = toy_rows[toy_rows.split == "train"]
    model = HalfLifeRegression(feats, alpha=0.0, l2=1e-4).fit(train, train["y"].to_numpy())
    w = model.weights()
    assert w["sqrt_unaided"] > 0.2  # more unaided recalls -> longer half-life
    assert w["sqrt_missed"] < -0.2  # more misses -> shorter half-life
    assert abs(w["sqrt_hinted"]) < abs(w["sqrt_unaided"])  # no true effect


def test_p_is_half_at_the_half_life(toy_rows):
    feats = ["bias", "sqrt_unaided"]
    model = HalfLifeRegression(feats).fit(toy_rows, toy_rows["y"].to_numpy())
    rows = toy_rows.head(5).copy()
    rows["delta_days"] = model.half_life(rows)
    np.testing.assert_allclose(model.predict_proba(rows), 0.5, rtol=1e-6)


def test_save_load_round_trip(tmp_path, toy_rows):
    model = HalfLifeRegression(["bias", "sqrt_unaided", "sqrt_missed"]).fit(
        toy_rows, toy_rows["y"].to_numpy()
    )
    model.save(tmp_path)
    again = HalfLifeRegression.load(tmp_path)
    np.testing.assert_allclose(again.predict_proba(toy_rows), model.predict_proba(toy_rows))
    assert again.params() == pytest.approx(model.params())
