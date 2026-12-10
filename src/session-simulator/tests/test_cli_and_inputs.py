"""CLI wiring, ground-truth validation and policy edge cases, on a tiny fake family."""

import json

import pandas as pd
import pytest

from simulator import __main__ as cli
from simulator.patient import load_patients
from simulator.policies import AdaptivePolicy, BaselinePolicy, CueState, RandomPolicy


def test_dataset_command_writes_the_files_and_prints_the_manifest(tiny_family, tmp_path, capsys):
    """`simulator dataset` parses its comma lists and writes one row set per policy and seed."""
    syn, truth = tiny_family
    out = tmp_path / "out"
    argv = ["--synthetic-dir", str(syn), "--truth-dir", str(truth), "dataset", "--out", str(out)]
    argv += ["--generated", "", "--policies", "baseline, random", "--seeds", "1,2"]
    argv += ["--sessions", "2"]
    assert cli.main(argv) == 0
    manifest = json.loads(capsys.readouterr().out)
    assert manifest["config"] == {
        "generated": [],
        "policies": ["baseline", "random"],
        "seeds": [1, 2],
        "sessions": 2,
    }
    sessions = pd.read_parquet(out / "sessions.parquet")
    assert len(sessions) == manifest["counts"]["sessions"] == 2 * 2 * 2


def test_to_db_command_passes_its_arguments_through(tiny_family, monkeypatch, capsys):
    """`simulator to-db` calls write_seed_sessions with the dirs, session count and seed."""
    import simulator.to_db

    calls = []
    monkeypatch.setattr(
        simulator.to_db, "write_seed_sessions", lambda *a: calls.append(a) or "done"
    )
    syn, truth = tiny_family
    argv = ["--synthetic-dir", str(syn), "--truth-dir", str(truth), "to-db", "--sessions", "4"]
    assert cli.main(argv) == 0
    assert calls == [(syn, truth, 4, 1)]
    assert capsys.readouterr().out == "done\n"


def test_data_version_changes_with_the_config(tiny_family):
    """Same inputs but a different setting give a different data version."""
    config = {"generated": [], "policies": ["baseline"], "seeds": [1], "sessions": 2}
    a = cli.data_version(*tiny_family, config)
    assert a == cli.data_version(*tiny_family, dict(config))
    assert a != cli.data_version(*tiny_family, {**config, "sessions": 3})


def test_unknown_forgetting_rule_is_rejected(tiny_family):
    """A truth file with a rule the simulator does not implement fails loudly."""
    syn, truth = tiny_family
    path = truth / "fam-tiny.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "forgetting_rule": "linear"}))
    with pytest.raises(ValueError, match="unknown forgetting rule"):
        load_patients(syn, truth, [])


def test_memory_without_baseline_strength_is_rejected(tiny_family):
    """Every memory in family.json needs a hidden strength in the truth file."""
    syn, truth = tiny_family
    path = truth / "fam-tiny.json"
    doc = json.loads(path.read_text())
    del doc["memories"]["m2"]
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="no baseline_strength for \\['m2'\\]"):
        load_patients(syn, truth, [])


def test_generated_datasets_load_from_their_own_folders(tiny_family):
    """A named generated dataset adds its families, with truth from truth/generated/<name>."""
    syn, truth = tiny_family
    gen_syn = syn / "generated" / "v9" / "families" / "fam-gen"
    gen_syn.mkdir(parents=True)
    family = json.loads((syn / "families" / "fam-tiny" / "family.json").read_text())
    (gen_syn / "family.json").write_text(json.dumps({**family, "family_id": "fam-gen"}))
    (truth / "generated" / "v9").mkdir(parents=True)
    (truth / "generated" / "v9" / "fam-gen.json").write_text((truth / "fam-tiny.json").read_text())
    assert [p.family_id for p in load_patients(syn, truth, ["v9"])] == ["fam-tiny", "fam-gen"]


def test_every_policy_stops_when_all_memories_were_cued(tiny_family):
    """Once each memory was cued this session, no policy offers another cue."""
    (patient,) = load_patients(*tiny_family, [])
    state = CueState(
        family_id=patient.family_id,
        memories=patient.memories,
        history=[],
        now_day=0.0,
        ref_year=2025,
        session_index=0,
        seed=1,
        cued_this_session={m.memory_id for m in patient.memories},
    )
    policies = [BaselinePolicy(), RandomPolicy(), AdaptivePolicy(lambda f: [0.5] * len(f))]
    assert [p.next_cue(state) for p in policies] == [None, None, None]


def test_adaptive_select_always_starts_at_hint_zero(tiny_family):
    """With start_levels=False the adaptive policy only picks memories, never a start hint."""
    (patient,) = load_patients(*tiny_family, [])
    state = CueState(patient.family_id, patient.memories, [], 0.0, 2025, 0, 1)

    def hard(feats):
        """Low p for every memory, which would start the cue at a high hint level."""
        return [0.05] * len(feats)

    assert AdaptivePolicy(hard).next_cue(state)[1] > 0
    select = AdaptivePolicy(hard, start_levels=False)
    assert select.name == "adaptive_select" and select.next_cue(state)[1] == 0
