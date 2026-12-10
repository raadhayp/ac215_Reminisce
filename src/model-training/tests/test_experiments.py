"""Experiment drivers E1-E3 and E5, save/load, and the final test, with training stubbed."""

import json

import pytest

from reminisce_common.features import FEATURE_SETS
from trainer import experiments


@pytest.fixture
def runs(monkeypatch):
    """Replace train.run with a stub that records each call's arguments."""
    calls = []

    def fake_run(df, dv, family, feature_set="full", params=None, **kw):
        calls.append({"family": family, "feature_set": feature_set, "params": params, **kw})
        return {"family": family, "name": kw.get("name"), "metrics": {}}

    monkeypatch.setattr(experiments.train, "run", fake_run)
    return calls


def test_e1_runs_every_family_once(runs):
    """E1: one default run per model family, in the fixed order, all in group E1."""
    experiments.e1(None, "dv")
    assert [c["family"] for c in runs] == list(experiments.FAMILY_ORDER)
    assert {c["group"] for c in runs} == {"E1"}


def test_e2_grows_the_feature_set_for_hlr_and_logistic(runs):
    """E2: every feature set for HLR, then for logistic."""
    experiments.e2(None, "dv")
    assert [c["feature_set"] for c in runs] == list(FEATURE_SETS) * 2
    assert runs[0]["family"] == "hlr" and runs[-1]["family"] == "logistic"


def test_grid_is_every_combination_in_order():
    """_grid expands a parameter grid into all combinations, first key varying slowest."""
    combos = experiments._grid({"a": [1, 2], "b": ["x", "y"]})
    assert combos == [
        {"a": 1, "b": "x"},
        {"a": 1, "b": "y"},
        {"a": 2, "b": "x"},
        {"a": 2, "b": "y"},
    ]


def test_e3_offline_sweeps_the_whole_grid(runs, monkeypatch):
    """Offline, E3 runs each grid point once; MLP sizes like '32-16' become [32, 16]."""
    monkeypatch.setattr(experiments.tracking, "mode", lambda: "offline")
    experiments.e3(None, "dv", ("mlp",))
    assert len(runs) == len(experiments._grid(experiments.GRIDS["mlp"])) == 12
    assert {tuple(c["params"]["hidden"]) for c in runs} == {(16,), (32,), (64,), (32, 16)}
    assert runs[0]["name"] == "E3-mlp-hidden=16-alpha=0.0001"


def test_e5_trains_on_growing_shares_of_train_families(runs, toy_rows):
    """E5: the winner and HLR each on 25/50/100% of train families; smaller shares are subsets."""
    out = experiments.e5(toy_rows, "dv", "logistic", {"C": 1.0})
    assert [(r["family"], r["train_share"], r["train_families"]) for r in out] == [
        ("logistic", 0.25, 1),
        ("logistic", 0.5, 2),
        ("logistic", 1.0, 4),
        ("hlr", 0.25, 1),
        ("hlr", 0.5, 2),
        ("hlr", 1.0, 4),
    ]
    masks = [c["train_mask"] for c in runs[:3]]
    assert all((masks[i] <= masks[i + 1]).all() for i in range(2))  # nested shares
    assert runs[0]["params"] == {"C": 1.0} and runs[3]["params"] == {}


def test_save_strips_models_and_load_reads_it_back(tmp_path, monkeypatch):
    """Saved results keep metrics but drop the fitted model and predictions."""
    monkeypatch.setattr(experiments, "RESULTS", tmp_path / "results")
    experiments.save("E1", [{"family": "hlr", "model": object(), "predictions": [0.5]}])
    assert experiments.load("E1") == [{"family": "hlr"}]
    experiments.save("selection", {"winner": "hlr"})  # a dict is saved as is
    assert json.loads((tmp_path / "results" / "selection.json").read_text())["winner"] == "hlr"


def test_final_test_scores_the_winner_on_test_once(toy_rows, tmp_path, monkeypatch):
    """final_test trains the winner, scores the test split, adds the true-p ceiling and a figure."""
    monkeypatch.setattr(experiments, "FIGURES", tmp_path / "figs")
    monkeypatch.setattr(experiments.evaluate, "per_memory_report", lambda rows, p: {"n": len(p)})
    selection = {"winner": "logistic", "params": {"C": 1.0}}
    result, model = experiments.final_test(toy_rows, "dv", selection, str(tmp_path / "model"))
    n_test = int((toy_rows["split"] == "test").sum())
    assert result["metrics"]["n"] == result["oracle_true_p"]["n"] == n_test
    assert result["per_memory"] == {"n": n_test}
    assert "model" not in result and "predictions" not in result
    assert (tmp_path / "figs" / "calibration_test.png").is_file()
    assert len(model.predict_proba(toy_rows.head(2))) == 2
