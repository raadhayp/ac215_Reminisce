"""Session scoring on hand-written sessions, coverage, and the bootstrap CI."""

import numpy as np
import pandas as pd
import pytest

from reminisce_common import scoring
from trainer import metrics
from trainer.evaluate import (
    bootstrap_ci,
    composite,
    coverage_by_session,
    session_report,
)


def _cues(rows):
    return pd.DataFrame(
        rows,
        columns=["outcome", "hint_level", "start_hint_level", "resonance", "response_latency_ms"],
    )


def test_report_card_on_a_hand_written_session():
    cues = _cues(
        [
            ("unaided", 0, 0, "high", 2000),
            ("hinted", 1, 0, "high", 4000),
            ("hinted", 3, 0, "medium", 9000),
            ("missed", 3, 0, "low", 15000),
        ]
    )
    card = session_report(cues, coverage_ok=True)
    assert card["recall_score"] == pytest.approx((1 + 0.67 + 0.1 + 0) / 4)
    assert card["hint_cost"] == pytest.approx((0 + 1 + 3 + 4) / 4)
    assert card["resonance_high"] == 0.5 and card["resonance_low"] == 0.25
    assert card["median_latency_ms"] == 6500
    assert card["failed_attempts"] == pytest.approx((0 + 1 + 3 + 3) / 4)
    expected = 0.6 * card["recall_score"] + 0.2 * 0.5 + 0.2 * (1 - 2.0 / 4)
    assert card["composite"] == pytest.approx(expected)


def test_coverage_violation_zeroes_the_composite():
    assert composite(1.0, 1.0, 0.0, coverage_ok=False) == 0.0
    assert composite(1.0, 1.0, 0.0, coverage_ok=True) == pytest.approx(1.0)


def test_incorrect_counts_as_no_recall():
    card = session_report(_cues([("incorrect", 0, 0, "low", 3000)]), True)
    assert card["recall_score"] == 0.0 and card["hint_cost"] == 4.0


def test_coverage_by_session():
    att = pd.DataFrame(
        {"session_index": [0, 1, 2, 3, 4, 5, 6], "event_id": ["a", "b", "a", "a", "a", "a", "a"]}
    )
    ok = coverage_by_session(att, ["a", "b"], 7)
    # b was cued in session 1 only: the window 1..5 covers it, the window 2..6 does not.
    assert ok == [True, True, True, True, True, True, False]


def test_shared_scoring_matches_the_evaluator():
    """The API scores real sessions with reminisce_common.scoring; pin it to session_report."""
    rows = [
        ("unaided", 0, 0, "high", 2000),
        ("hinted", 2, 0, None, None),
        ("incorrect", 1, 0, "low", 9000),
        ("missed", 3, 0, "medium", 15000),
    ]
    card = session_report(_cues(rows), coverage_ok=True)
    cues = [
        dict(
            zip(
                ["outcome", "hint_level", "start_hint_level", "resonance", "response_latency_ms"],
                r,
                strict=True,
            )
        )
        for r in rows
    ]
    shared = scoring.session_card(cues, coverage_ok=True)
    for key in (
        "cues",
        "recall_score",
        "hint_cost",
        "unaided_rate",
        "resonance_high",
        "resonance_medium",
        "resonance_low",
        "median_latency_ms",
        "composite",
    ):
        assert shared[key] == pytest.approx(card[key]), key
    att = pd.DataFrame({"session_index": [0, 1, 2, 3, 4, 5, 6], "event_id": list("abaaaaa")})
    by_session = [set(g) for _, g in att.groupby("session_index")["event_id"]]
    assert [ok for ok, _ in scoring.coverage(by_session, ["a", "b"])] == coverage_by_session(
        att, ["a", "b"], 7
    )


def test_bootstrap_ci_contains_the_true_difference():
    rng = np.random.default_rng(3)
    true_diff = 0.05
    diffs = true_diff + rng.normal(0, 0.1, 400)
    mean, lo, hi = bootstrap_ci(diffs, seed=1)
    assert lo < true_diff < hi
    assert lo < mean < hi and hi - lo < 0.05


def test_ece_is_zero_for_perfect_bins_and_large_when_off():
    y = np.array([0, 1] * 50)
    assert metrics.ece(y, np.full(100, 0.5)) == pytest.approx(0.0)
    assert metrics.ece(y, np.full(100, 0.95)) == pytest.approx(0.45)
