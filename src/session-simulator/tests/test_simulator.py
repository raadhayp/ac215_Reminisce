"""Simulator: determinism, forgetting, hints, fairness across policies, output location."""

from pathlib import Path

import pandas as pd
import pytest

from simulator import recall
from simulator.__main__ import build_dataset
from simulator.patient import FORGETTING_RULES, inputs_hash, load_patients
from simulator.policies import AdaptivePolicy, BaselinePolicy, RandomPolicy
from simulator.simulate import schedule, simulate

REPO = Path(__file__).resolve().parents[3]
SYN, TRUTH = REPO / "data" / "synthetic", REPO / "data" / "ground_truth"


@pytest.fixture(scope="module")
def patients():
    return load_patients(SYN, TRUTH, generated=[])


def test_seed_patients_load_with_every_rule_known(patients):
    assert {p.family_id for p in patients} == {"fam-marsh", "fam-okafor", "fam-russo"}
    assert all(p.forgetting_rule in FORGETTING_RULES for p in patients)


def test_same_seed_same_output(patients):
    a = simulate(patients[0], BaselinePolicy(), 6, seed=7)
    b = simulate(patients[0], BaselinePolicy(), 6, seed=7)
    c = simulate(patients[0], BaselinePolicy(), 6, seed=8)
    assert a == b
    assert a[1] != c[1]


@pytest.mark.parametrize("rule", FORGETTING_RULES)
def test_retention_falls_with_time(rule):
    values = [
        recall.retention(rule, d, stability=20.0, memory_age_years=5) for d in (0, 1, 5, 30, 200)
    ]
    assert values == sorted(values, reverse=True)
    assert values[0] == pytest.approx(1.0) and values[-1] < 0.5


def test_retrograde_rule_hurts_recent_memories_more():
    recent = recall.retention("retrograde_gradient", 20, 20.0, memory_age_years=1)
    remote = recall.retention("retrograde_gradient", 20, 20.0, memory_age_years=50)
    assert recent < remote


def test_hints_increase_recall():
    ps = [recall.hinted_p(0.3, level, 0.12) for level in range(4)]
    assert ps == sorted(ps) and ps[3] > ps[0]


def test_review_effect_rewards_hard_successes():
    easy = recall.updated_stability(10.0, r=0.95, recalled=True, level=0, severity=0.0)
    hard = recall.updated_stability(10.0, r=0.3, recalled=True, level=0, severity=0.0)
    miss = recall.updated_stability(10.0, r=0.3, recalled=False, level=3, severity=0.0)
    assert hard > easy > 10.0 > miss


def test_policies_share_schedule_and_rows_match_db_shape(patients):
    p = patients[1]
    base_sessions, base = simulate(p, BaselinePolicy(), 5, seed=3)
    rand_sessions, _ = simulate(p, RandomPolicy(), 5, seed=3)
    assert [s["day"] for s in base_sessions] == [s["day"] for s in rand_sessions]
    assert [s["day"] for s in base_sessions] == [d for d, _ in schedule(p.family_id, 5, 3)]
    db_columns = {
        "session_id",
        "family_id",
        "event_id",
        "hint_level",
        "outcome",
        "resonance",
        "response_latency_ms",
        "days_since_last_attempt",
        "created_at",
    }
    for row in base:
        assert db_columns <= set(row)
        assert 0 <= row["hint_level"] <= 3 and row["start_hint_level"] == 0
        assert row["outcome"] in ("unaided", "hinted", "missed", "incorrect")
        if row["outcome"] == "unaided":
            assert row["hint_level"] == 0
        assert 0.0 < row["true_p"] < 1.0


def test_no_memory_repeats_within_a_session(patients):
    _, attempts = simulate(patients[2], RandomPolicy(), 8, seed=1)
    df = pd.DataFrame(attempts)
    assert not df.duplicated(["session_id", "event_id"]).any()


def test_writes_only_inside_its_output_dir(tmp_path):
    out = tmp_path / "out"
    before = {p for p in tmp_path.rglob("*")}
    manifest = build_dataset(out, SYN, TRUTH, [], ["baseline"], [1], 3)
    created = {p for p in tmp_path.rglob("*")} - before
    assert created and all(out == p or out in p.parents for p in created)
    assert manifest["data_version"].startswith("sim-")
    assert manifest["counts"]["families"] == 3
    assert set(pd.read_parquet(out / "families.parquet").columns) == {
        "family_id",
        "forgetting_rule",
        "profile",
    }


def test_adaptive_policy_keeps_coverage_over_20_simulated_sessions(patients):
    """Even a predictor that loves one memory cannot starve the others for 5 sessions."""

    def biased(feats):
        return [0.6 if f["memory_age_decades"] > 3 else 0.99 for f in feats]

    for patient in patients:
        _, attempts = simulate(patient, AdaptivePolicy(biased), 20, seed=2)
        df = pd.DataFrame(attempts)
        for memory in patient.memories:
            sessions = sorted(set(df[df.event_id == memory.memory_id].session_index))
            gaps = [b - a for a, b in zip([-1, *sessions], [*sessions, 20], strict=True)]
            assert max(gaps) <= 5, (patient.family_id, memory.memory_id, sessions)


def test_inputs_hash_covers_every_truth_file(tmp_path):
    """A seed family's truth file changes the data version whatever the family is called."""
    import shutil

    syn, truth = tmp_path / "synthetic", tmp_path / "truth"
    shutil.copytree(SYN / "families", syn / "families")
    shutil.copytree(TRUTH, truth, ignore=shutil.ignore_patterns("generated*", "*.md"))
    before = inputs_hash(syn, truth, [])
    (truth / "pilot-01.json").write_text("{}")
    assert inputs_hash(syn, truth, []) != before
