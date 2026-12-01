"""Session scoring shared by the evaluator and the API's progress view."""

import pytest

from reminisce_common.scoring import composite, coverage, cue_credit, hint_needed, session_card


def _cue(outcome, hint, resonance=None, latency=None):
    return {
        "outcome": outcome,
        "hint_level": hint,
        "resonance": resonance,
        "response_latency_ms": latency,
    }


def test_credit_scale_and_hint_needed():
    assert [cue_credit("hinted", h) for h in range(4)] == [1.0, 0.67, 0.33, 0.1]
    assert cue_credit("missed", 0) == cue_credit("incorrect", 0) == cue_credit(None, 0) == 0.0
    assert hint_needed("hinted", 2) == 2 and hint_needed("missed", 3) == 4


def test_card_numbers_on_a_small_session():
    card = session_card(
        [
            _cue("unaided", 0, "high", 1000),
            _cue("hinted", 2, "high", 3000),
            _cue("missed", 3, "low"),
            _cue("hinted", 1),  # not rated, no latency
        ],
        coverage_ok=True,
    )
    assert card["cues"] == 4
    assert card["recall_score"] == pytest.approx((1 + 0.33 + 0 + 0.67) / 4)  # 0.5
    assert card["hint_cost"] == pytest.approx((0 + 2 + 4 + 1) / 4)  # 1.75
    assert card["mean_hint_level"] == pytest.approx(1.5)
    assert card["unaided_rate"] == 0.25
    assert card["resonance_rated"] == 3
    assert card["resonance_high"] == pytest.approx(2 / 3) and card["resonance_medium"] == 0.0
    assert card["median_latency_ms"] == 2000.0
    assert card["composite"] == pytest.approx(0.6 * 0.5 + 0.2 * 2 / 3 + 0.2 * (1 - 1.75 / 4))


def test_card_without_ratings_or_latency():
    card = session_card([_cue("unaided", 0)], coverage_ok=False)
    assert card["resonance_high"] == 0.0 and card["median_latency_ms"] is None
    assert card["composite"] == 0.0 == composite(1.0, 0.0, 0.0, coverage_ok=False)


def test_coverage_rule_and_share():
    cued = [{"a"}, {"b"}, {"a"}, {"a"}, {"a"}, {"a"}]
    out = coverage(cued, ["a", "b", "c"], window=5)
    # The rule is checked from the 5th session on; c is never cued, so it fails there.
    assert [ok for ok, _ in out] == [True, True, True, True, False, False]
    assert [round(s, 2) for _, s in out] == [0.33, 0.67, 0.67, 0.67, 0.67, 0.67]
    assert coverage([{"a"}], []) == [(True, 1.0)]
