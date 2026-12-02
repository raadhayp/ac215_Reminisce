"""Per-memory evaluation (M4) and E4 across forgetting rules, on small hand-made data."""

import numpy as np
import pandas as pd
import pytest

from trainer import experiments
from trainer.evaluate import per_memory_report


def _rows():
    """Two memories cued 12 times each in one run: one gets easier, one stays hard."""
    rows = []
    for memory, ys, lp, weight in (
        ("m1", [0] * 4 + [1] * 4 + [1] * 4, "childhood", 5),
        ("m2", [0] * 12, "recent", 2),
    ):
        for day, y in enumerate(ys):
            rows.append(
                {
                    "family_id": "f1",
                    "memory_id": memory,
                    "policy": "baseline",
                    "seed": 1,
                    "day": day,
                    "y": y,
                    "lp_childhood": float(lp == "childhood"),
                    "lp_young_adult": 0.0,
                    "lp_midlife": 0.0,
                    "lp_recent": float(lp == "recent"),
                    "emotional_weight": (weight - 3) / 2,
                }
            )
    return pd.DataFrame(rows)


def test_per_memory_report_on_known_cues():
    rows = _rows()
    p = np.where(rows["memory_id"] == "m1", np.linspace(0.1, 0.9, 24)[:24], 0.1)[: len(rows)]
    report = per_memory_report(rows, p)
    t = report["trajectory"]
    assert t["memory_runs"] == 2
    assert t["share_improving"] == 0.5 and t["share_declining"] == 0.0
    assert t["mean_observed_change"] == pytest.approx(0.5)  # m1: 0 -> 1, m2: 0 -> 0
    cal = report["calibration"]
    assert cal["memories"] == 2
    by_period = {g["life_period"]: g for g in report["by_life_period"]}
    assert by_period["recent"]["observed"] == 0.0
    assert by_period["recent"]["gap"] == pytest.approx(0.1)
    weights = {g["weight"] for g in report["by_emotional_weight"]}
    assert weights == {2, 5}


def test_e4_trains_on_each_rule_and_tests_on_all(toy_rows, monkeypatch):
    rules = ["exponential", "power_law", "retrograde_gradient"]
    df = toy_rows.assign(forgetting_rule=toy_rows["family_id"].map(lambda f: rules[int(f[-1]) % 3]))
    calls = []

    def fake_run(df_, dv, fam, fs, **kw):
        calls.append(kw)
        assert not (kw["train_mask"] & kw["eval_mask"]).any()  # never test on training rows
        return {"family": fam, "metrics": {}, "name": kw["name"]}

    monkeypatch.setattr(experiments.train, "run", fake_run)
    out = experiments.e4(df, "dv", ("hlr",))
    pairs = {(r["train_rule"], r["test_rule"]) for r in out}
    assert {tr for tr, _ in pairs} == set(rules)
    for tr in rules:  # every other rule is always scored
        assert {(tr, te) for te in rules if te != tr} <= pairs
    # In distribution only where that rule has test families (here only fam-5's rule).
    assert ("retrograde_gradient", "retrograde_gradient") in pairs
    assert ("exponential", "exponential") not in pairs
