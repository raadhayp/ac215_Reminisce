"""Recall-model features: counts, connectivity, and the dataset-side MemoryInfo builder."""

import json
import math
from pathlib import Path

import pytest

from reminisce_common.features import (
    ALL_FEATURES,
    DELTA,
    FEATURE_SETS,
    FIRST_CUE_DELTA_DAYS,
    Attempt,
    MemoryInfo,
    build_features,
    connectivity,
    memory_infos_from_family,
)

SEED_DIR = Path(__file__).resolve().parents[3] / "data" / "synthetic" / "families"


def _memory(**kw) -> MemoryInfo:
    base = dict(
        memory_id="m1",
        family_id="fam-t",
        year=1990,
        life_period="young_adult",
        emotional_weight=5,
        verified_fact_count=4,
        has_conflict=False,
        n_people=2,
        has_voice_note=True,
        connectivity=3,
    )
    return MemoryInfo(**{**base, **kw})


def test_connectivity_on_hand_built_graph():
    graph = {"a": {"Ann", "Bo"}, "b": {"Bo"}, "c": {"Cy"}, "d": set(), "e": {"Ann", "Cy"}}
    assert connectivity(graph) == {"a": 2, "b": 1, "c": 1, "d": 0, "e": 2}


def test_counts_delta_and_last_hint():
    history = [
        Attempt("m1", 1.0, 0, "unaided"),
        Attempt("m1", 3.0, 2, "hinted"),
        Attempt("m1", 5.0, 3, "missed"),
        Attempt("m1", 6.0, 0, "unaided"),
        Attempt("other", 6.5, 0, "missed"),  # another memory: ignored
        Attempt("m1", 20.0, 0, "unaided"),  # in the future: ignored
    ]
    f = build_features(_memory(), history, now_day=10.0, ref_year=2026)
    assert f["sqrt_unaided"] == pytest.approx(math.sqrt(2))
    assert f["sqrt_hinted"] == 1.0 and f["sqrt_missed"] == 1.0
    assert f[DELTA] == pytest.approx(4.0)
    assert f["log_delta_days"] == pytest.approx(math.log1p(4.0))
    assert f["last_hint_level"] == 0.0
    assert f["memory_age_decades"] == pytest.approx(3.6)
    assert f["lp_young_adult"] == 1.0 and f["lp_recent"] == 0.0
    assert f["emotional_weight"] == 1.0
    assert set(ALL_FEATURES) <= set(f)


def test_never_cued_uses_the_fixed_first_delta():
    f = build_features(_memory(year=None, emotional_weight=None), [], 0.0, 2026)
    assert f[DELTA] == FIRST_CUE_DELTA_DAYS
    assert f["sqrt_unaided"] == f["sqrt_missed"] == 0.0
    assert f["memory_age_decades"] == 0.0 and f["emotional_weight"] == 0.0


def test_feature_sets_grow_by_one_group_each():
    names = list(FEATURE_SETS)
    assert names == ["counts", "counts+memory", "counts+memory+graph", "full"]
    for small, big in zip(names, names[1:], strict=False):
        assert set(FEATURE_SETS[small]) < set(FEATURE_SETS[big])


def test_dataset_builder_resolves_names_like_the_processor():
    family = json.loads((SEED_DIR / "fam-marsh" / "family.json").read_text())
    infos = {m.memory_id: m for m in memory_infos_from_family(family)}
    assert len(infos) == len(family["memories"])
    # "Ben" in h05 is Benjamin Marsh; the focal person is never counted as a companion.
    assert "Benjamin Marsh" in infos["h05"].people
    assert all("Helen Marsh" not in m.people for m in infos.values())
    assert infos["h02"].n_people == 0 and infos["h02"].connectivity == 0


def test_dataset_builder_is_deterministic():
    family = json.loads((SEED_DIR / "fam-russo" / "family.json").read_text())
    assert memory_infos_from_family(family) == memory_infos_from_family(family)
