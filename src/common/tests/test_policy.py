"""Adaptive policy: hint thresholds, coverage, deterministic ties."""

import random

import pytest

from reminisce_common.policy import (
    COVERAGE_WINDOW,
    Candidate,
    choose_next,
    round_robin_order,
    start_hint_level,
)


@pytest.mark.parametrize(
    ("p", "level"),
    [(0.95, 0), (0.7, 0), (0.69, 1), (0.5, 1), (0.49, 2), (0.3, 2), (0.29, 3), (0.0, 3)],
)
def test_start_hint_level_thresholds(p, level):
    assert start_hint_level(p) == level


def test_closest_to_target_when_nothing_is_overdue():
    pool = [Candidate("a", 0.9, 1), Candidate("b", 0.55, 1), Candidate("c", 0.2, 1)]
    chosen, level = choose_next(pool)
    assert chosen.memory_id == "b" and level == 1


def test_overdue_memory_comes_first_even_if_easy():
    pool = [Candidate("a", 0.6, 1), Candidate("b", 0.99, COVERAGE_WINDOW - 1)]
    assert choose_next(pool)[0].memory_id == "b"


def test_ties_break_by_memory_id_and_skip_cued():
    pool = [Candidate("b", 0.6, 1), Candidate("a", 0.6, 1)]
    assert choose_next(pool)[0].memory_id == "a"
    assert choose_next(pool, {"a"})[0].memory_id == "b"
    assert choose_next(pool, {"a", "b"}) is None


def test_coverage_holds_over_20_sessions():
    """Random predictions, 8 memories, 4 cues per session: nobody waits 5 sessions."""
    rng = random.Random(0)
    memories = [f"m{i}" for i in range(8)]
    last_cued: dict[str, int] = {}
    for session in range(20):
        cued: set[str] = set()
        for _ in range(4):
            pool = [
                Candidate(m, rng.random(), session - last_cued[m] if m in last_cued else None)
                for m in memories
            ]
            chosen, _ = choose_next(pool, cued)
            cued.add(chosen.memory_id)
            last_cued[chosen.memory_id] = session
        for m in memories:
            assert session - last_cued.get(m, -1) < COVERAGE_WINDOW


def test_round_robin_order_is_seeded_and_input_order_free():
    order = round_robin_order(["a", "b", "c"], 42, "fam")
    assert order == round_robin_order(["c", "b", "a"], 42, "fam")
    assert sorted(order) == ["a", "b", "c"]
