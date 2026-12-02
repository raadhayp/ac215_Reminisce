"""Every check catches one deliberately broken family (or corpus)."""

import json
from pathlib import Path

import pytest
from conftest import fake_embed

from generator import checks
from generator.specs import Labels, NearMissLabel, Plan, TruthPlan


@pytest.fixture
def family(dataset_copy, ci_config):
    """(family.json dict, its folder, its spec, its labels, config) for gen-ci-002."""
    out, _ = dataset_copy
    folder = out / "families" / "gen-ci-002"
    data = json.loads((folder / "family.json").read_text())
    plan = Plan.model_validate_json((out / "specs.json").read_text())
    spec = next(f for f in plan.families if f.family_id == "gen-ci-002")
    labels = Labels.model_validate_json((out / "labels.json").read_text()).for_family("gen-ci-002")
    return data, folder, spec, labels, ci_config


def run(family, check_files=True):
    data, folder, spec, labels, config = family
    return checks.check_family(data, folder, spec, labels, config, fake_embed, check_files)


def plain_upload(family):
    """The first upload that is not a labeled hard case."""
    data, _, _, labels, _ = family
    busy = {s.memory_key for s in labels.sparse_items} | {
        s.memory_key for s in labels.same_event_pairs
    }
    busy |= {a.memory_key for a in labels.aliases}
    busy |= {k for n in labels.near_miss_pairs for k in n.memory_keys}
    memory = next(m for m in data["memories"] if m["memory_key"] not in busy)
    return memory, memory["uploads"][0]


def test_valid_family_passes_everything(family):
    assert all(problems == [] for problems in run(family).values())


def test_schema(family):
    del family[0]["people"]
    assert run(family)["schema"]


def test_consistency(family):
    family[0]["memories"][0]["uploads"][0]["uploader"] = "A Stranger"
    assert any("not in the family" in p for p in run(family)["consistency"])


def test_consistency_checks_media_files_only_when_asked(family):
    photo = family[1] / family[0]["memories"][0]["uploads"][0]["photo"]["file"]
    photo.unlink()
    assert run(family, check_files=False)["consistency"] == []
    assert any("photo file not found" in p for p in run(family)["consistency"])


def test_narrative_word_count_and_names(family):
    _, upload = plain_upload(family)
    upload["notes"] = "A nice day out."
    problems = run(family)["narrative"]
    assert any("words" in p for p in problems)
    assert any("do not name" in p for p in problems)


def test_narrative_caption_repeating_notes(family):
    _, upload = plain_upload(family)
    upload["caption"] = " ".join(upload["notes"].split()[:6])
    assert any("caption repeats" in p for p in run(family)["narrative"])


def test_life_period(family):
    memory, upload = plain_upload(family)
    birth = next(p["birth_year"] for p in family[0]["people"] if p["is_focal"])
    upload["approx_date"] = str(birth + 70)  # far outside any planned period for a young person
    upload["notes"] += " That was 1901."
    problems = run(family)["life_period"]
    assert any("planned" in p for p in problems)
    assert any("notes say 1901" in p for p in problems)


def test_near_duplicates(family):
    data = family[0]
    data["memories"][1]["uploads"][0]["notes"] = data["memories"][0]["uploads"][0]["notes"]
    assert any("near-duplicates" in p for p in run(family)["near_duplicates"])


def test_near_miss_pairs_are_exempt_from_near_duplicates(family):
    data, _, _, labels, _ = family
    first, second = data["memories"][0]["memory_key"], data["memories"][1]["memory_key"]
    data["memories"][1]["uploads"][0]["notes"] = data["memories"][0]["uploads"][0]["notes"]
    labels.near_miss_pairs = [NearMissLabel(family_id="gen-ci-002", memory_keys=(first, second))]
    assert run(family)["near_duplicates"] == []


def test_isolation(family):
    family[0]["people"][0]["forgetting_rule"] = "power_law"
    problems = run(family)["isolation"]
    assert any("forgetting_rule" in p for p in problems)
    assert any("power_law" in p for p in problems)


def test_content_clinical_wording_and_names_in_photo_prompts(family):
    _, upload = plain_upload(family)
    upload["notes"] += " She was diagnosed with dementia."
    first_name = family[0]["people"][1]["name"].split()[0]
    upload["photo"]["prompt"] = f"A photo of {first_name} smiling, no text"
    problems = run(family)["content"]
    assert any("dementia" in p for p in problems)
    assert any("diagnos" in p for p in problems)
    assert any("photo prompt names" in p for p in problems)


def test_content_does_not_flag_ordinary_words(family):
    _, upload = plain_upload(family)
    upload["notes"] += " She was patient with the patients on her ward."
    assert run(family)["content"] == []


def test_template_collapse(ci_config):
    same = "we all went down to the lake and swam until the sun went down"
    problems, share = checks.template_collapse_problems({"a": [same], "b": [same]}, ci_config)
    assert share == 1.0 and problems
    problems, share = checks.template_collapse_problems(
        {"a": ["one two three four five six"], "b": ["seven eight nine ten eleven twelve"]},
        ci_config,
    )
    assert share == 0.0 and not problems


def test_template_writer_has_its_own_collapse_limit(ci_config):
    text = {"a": ["we all went down to the lake and swam"], "b": ["we all went down to the lake"]}
    strict = ci_config.model_copy(
        update={
            "validation": ci_config.validation.model_copy(
                update={"max_repeated_5gram_share": 0.05, "max_repeated_5gram_share_template": 0.9}
            )
        }
    )
    assert checks.template_collapse_problems(text, strict, "llm")[0]
    assert not checks.template_collapse_problems(text, strict, "template")[0]


def test_coverage(dataset_copy, ci_config):
    out, truth = dataset_copy
    specs = Plan.model_validate_json((out / "specs.json").read_text()).families
    truths = TruthPlan.model_validate_json((truth / "truth_specs.json").read_text()).families
    axes = checks.coverage_axes(specs, truths, ci_config)
    assert checks.coverage_problems(axes, len(specs), ci_config) == [checks.SKIPPED]
    big = ci_config.model_copy(
        update={"validation": ci_config.validation.model_copy(update={"min_families_for_rates": 1})}
    )
    skewed = [s.model_copy(update={"culture": "italian"}) for s in specs]
    axes = checks.coverage_axes(skewed, truths, big)
    assert any("culture=nigerian" in p for p in checks.coverage_problems(axes, len(specs), big))


def test_hard_cases(dataset_copy, ci_config):
    from reminisce_common.family_data import SyntheticFamily

    out, _ = dataset_copy
    labels = Labels.model_validate_json((out / "labels.json").read_text())
    families = {
        p.parent.name: SyntheticFamily.model_validate_json(p.read_text())
        for p in out.glob("families/*/family.json")
    }
    realized, problems = checks.realized_hard_cases(families, labels)
    assert problems == []
    label = labels.same_event_pairs[0]
    memory = next(m for m in families[label.family_id].memories if m.memory_key == label.memory_key)
    memory.uploads = memory.uploads[:1]  # the second relative's upload is gone
    _, problems = checks.realized_hard_cases(families, labels)
    assert any("same-event label not realized" in p for p in problems)
    wanted = {"same_event_pairs": 5}
    big = ci_config.model_copy(
        update={"validation": ci_config.validation.model_copy(update={"min_families_for_rates": 1})}
    )
    assert checks.hard_case_rate_problems(realized, wanted, 2, big)
    assert checks.hard_case_rate_problems(realized, wanted, 2, ci_config) == [checks.SKIPPED]


def test_isolation_files(dataset_copy, tmp_path):
    out, truth = dataset_copy
    assert checks.isolation_file_problems(out, truth) == []
    (out / "leak.json").write_text(json.dumps({"m01": {"baseline_strength": 0.5}}))
    assert any("leak.json" in p for p in checks.isolation_file_problems(out, truth))
    assert any("inside the dataset" in p for p in checks.isolation_file_problems(out, out / "t"))


def test_hard_case_targets_round_down_so_a_dropped_family_does_not_fail_the_check():
    from generator import checks
    from generator.config import load_config

    config = load_config(Path(__file__).resolve().parents[3] / "configs/synthetic/v3.yaml")
    assert checks.hard_case_targets(config, 300, 2500)["same_event_pairs"] == 90
    assert checks.hard_case_targets(config, 299, 2490)["same_event_pairs"] == 89
