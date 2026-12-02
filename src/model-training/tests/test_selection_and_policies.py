"""The selection rule on hand-made results, and a small policy comparison."""

from pathlib import Path

import pytest

from simulator.patient import load_patients
from trainer import evaluate
from trainer.experiments import select

REPO = Path(__file__).resolve().parents[3]


def _r(family, log_loss, auc=0.65, ece=0.02, params=None):
    return {
        "family": family,
        "name": f"run-{family}",
        "params": params or {},
        "metrics": {"log_loss": log_loss, "auc": auc, "ece": ece},
    }


def test_tie_goes_to_the_simpler_model():
    e1 = [_r("constant", 0.70, 0.5), _r("per_memory", 0.66, 0.60)]
    e3 = [_r("lightgbm", 0.620), _r("logistic", 0.623), _r("mlp", 0.640), _r("hlr", 0.650)]
    sel = select(e1, e3)
    assert sel["winner"] == "logistic" and sel["beats_per_memory_auc"]


def test_calibration_gate_and_best_run_per_family():
    e1 = [_r("constant", 0.70, 0.5), _r("per_memory", 0.66, 0.60)]
    e3 = [
        _r("hlr", 0.60, ece=0.2),
        _r("logistic", 0.63, params={"C": 1}),
        _r("logistic", 0.62, params={"C": 0.1}),
        _r("lightgbm", 0.64),
        _r("mlp", 0.65),
    ]
    sel = select(e1, e3)
    assert "hlr" in sel["rejected_for_calibration"]
    assert sel["winner"] == "logistic" and sel["params"] == {"C": 0.1}


def test_no_winner_when_every_candidate_fails_calibration():
    e1 = [_r("constant", 0.70, 0.5, ece=0.3), _r("per_memory", 0.66, 0.60, ece=0.3)]
    e3 = [_r(f, 0.62, ece=0.2) for f in ("hlr", "logistic", "lightgbm", "mlp")]
    sel = select(e1, e3)
    assert sel["winner"] is None and "calibration" in sel["reason"]
    assert set(sel["rejected_for_calibration"]) == {f for f in sel["best_per_family"]}
    assert not sel["beats_per_memory_auc"]


def test_policy_comparison_runs_on_the_same_people():
    patients = load_patients(REPO / "data" / "synthetic", REPO / "data" / "ground_truth", [])
    profiles = {p.family_id: (p.forgetting_rule, p.profile) for p in patients}
    cards = evaluate.compare_policies(
        patients[:1], lambda feats: [0.8] * len(feats), [1], 6, profiles
    )
    assert set(cards.policy) == {"baseline", "random", "adaptive", "adaptive_select"}
    assert cards.groupby("policy").size().nunique() == 1  # same number of sessions each
    diffs = evaluate.paired_differences(cards, "adaptive", "baseline")
    assert set(diffs.metric) >= {"composite", "recall_score", "hint_cost"}
    sens = evaluate.sensitivity(cards)
    assert list(sens.weights) == list(evaluate.WEIGHTS)


@pytest.mark.parametrize("p", [0.8, 0.2])
def test_adaptive_start_level_follows_the_prediction(p):
    patients = load_patients(REPO / "data" / "synthetic", REPO / "data" / "ground_truth", [])
    profiles = {x.family_id: (x.forgetting_rule, x.profile) for x in patients}
    cards = evaluate.compare_policies(
        patients[:1], lambda feats: [p] * len(feats), [2], 3, profiles
    )
    adaptive = cards[cards.policy == "adaptive"]
    # p = 0.8 starts at hint 0 (nothing to fail before), p = 0.2 starts at hint 3.
    assert (adaptive["hint_cost"] >= (3 if p < 0.3 else 0)).all()
