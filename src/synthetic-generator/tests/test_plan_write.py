"""Planning, writing with retries, the LLM writer (mocked client), cost guard and truth."""

import json
from types import SimpleNamespace

import pytest
from conftest import CONFIGS, fake_embed

from generator import llm_writer
from generator.config import config_hash, load_config
from generator.cost import CostGuardError, guard
from generator.media import make_media
from generator.plan import build_plan
from generator.settings import GeneratorSettings
from generator.specs import WrittenFamily, WrittenMemory, WrittenUpload
from generator.template_writer import write_family
from generator.write import write_dataset


@pytest.fixture(scope="module")
def v2_plan():
    config = load_config(CONFIGS / "v2.yaml")
    return config, *build_plan(config, config_hash(CONFIGS / "v2.yaml"))


def test_v2_plan_has_the_configured_size_and_ids(v2_plan):
    config, plan, truth, _ = v2_plan
    assert len(plan.families) == config.families == len(truth.families)
    assert [f.family_id for f in plan.families][:2] == ["gen-v2-001", "gen-v2-002"]
    low, high = config.memories_per_family
    assert all(low <= len(f.memories) <= high for f in plan.families)


def test_v2_plan_includes_no_family_and_single_uploader_cases(v2_plan):
    _, plan, _, _ = v2_plan
    friends = [f for f in plan.families if f.structure == "friends_only"]
    single = [f for f in plan.families if f.structure == "single_uploader"]
    assert friends and single
    assert all(p.relationship == "friend" for f in friends for p in f.people if not p.is_focal)
    for family in single:
        uploaders = {u.uploader for m in family.memories for u in m.uploads}
        assert len(uploaders) == 1


def test_v2_plan_labels_every_hard_case_kind(v2_plan):
    config, plan, _, labels = v2_plan
    n = len(plan.families)
    assert len(labels.same_event_pairs) == round(config.hard_cases.same_event_rate * n)
    assert any(lbl.conflict_field for lbl in labels.same_event_pairs)
    assert labels.aliases and labels.near_miss_pairs and labels.sparse_items
    family = {f.family_id: f for f in plan.families}
    for lbl in labels.near_miss_pairs:
        a, b = (
            next(m for m in family[lbl.family_id].memories if m.memory_key == k)
            for k in lbl.memory_keys
        )
        assert a.uploads[0].place == b.uploads[0].place
        assert a.uploads[0].approx_date != b.uploads[0].approx_date


def test_decline_profiles_only_for_older_focal_people(v2_plan):
    config, plan, truth, _ = v2_plan
    births = {
        f.family_id: next(p.birth_year for p in f.people if p.is_focal) for f in plan.families
    }
    for t in truth.families:
        if t.profile != "healthy_baseline":
            assert config.reference_year - births[t.family_id] >= config.min_age_for_decline
        if t.forgetting_rule == "retrograde_gradient":
            assert t.profile != "healthy_baseline"


def test_retries_change_the_text_and_failures_are_dropped(v2_plan, tmp_path):
    config, plan, _, labels = v2_plan
    one = plan.model_copy(update={"families": plan.families[:1]})
    first = write_family(one.families[0], config.seed, attempt=0)
    assert first == write_family(one.families[0], config.seed, attempt=0)
    assert first != write_family(one.families[0], config.seed, attempt=1)
    strict = config.model_copy(
        update={"validation": config.validation.model_copy(update={"notes_words": (500, 600)})}
    )
    log = write_dataset(one, labels, strict, tmp_path, fake_embed, mock=True)
    [entry] = log.families
    assert entry.status == "dropped" and entry.attempts == config.max_retries + 1
    assert all(any("words" in p for p in attempt) for attempt in entry.problems)
    assert not (tmp_path / "families" / one.families[0].family_id).exists()
    assert (
        json.loads((tmp_path / "write_log.json").read_text())["families"][0]["status"] == "dropped"
    )


class FakeResponses:
    """Stands in for client.responses: returns template prose, counts calls."""

    def __init__(self, seed):
        self.calls, self.seed = [], seed

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            output_parsed=self.next_written,
            usage=SimpleNamespace(input_tokens=1200, output_tokens=3400),
            model="fake-model",
            id="resp_1",
        )


def test_llm_writer_uses_structured_outputs_and_caches(v2_plan, tmp_path):
    config, plan, _, labels = v2_plan
    spec = plan.families[0]
    settings = GeneratorSettings(
        mock_models=False, openai_api_key="test", generator_model="fake-model"
    )
    responses = FakeResponses(config.seed)
    responses.next_written = write_family(spec, config.seed, 0)
    client = SimpleNamespace(responses=responses)

    written, usage = llm_writer.write_family(spec, [], settings, tmp_path, client)
    assert written == responses.next_written and usage["input"] == 1200
    call = responses.calls[0]
    assert call["text_format"] is WrittenFamily and call["model"] == "fake-model"
    assert spec.focal_person in call["input"][0]["content"]
    assert "voice" not in json.loads(call["input"][0]["content"])["people"][0]

    again, usage = llm_writer.write_family(spec, [], settings, tmp_path, client)
    assert again == written and usage["cached"] and len(responses.calls) == 1
    assert usage["input"] == 1200  # the usage recorded when it was paid for
    llm_writer.write_family(spec, ["[narrative] fix it"], settings, tmp_path, client)
    assert len(responses.calls) == 2  # feedback is part of the cache key
    assert "fix it" in responses.calls[1]["input"][0]["content"]


def test_wrong_structure_from_the_writer_is_retried(v2_plan, tmp_path):
    config, plan, _, labels = v2_plan
    one = plan.model_copy(update={"families": plan.families[:1]})
    good = write_family(one.families[0], config.seed, 0)
    bad = WrittenFamily(
        memories=[
            WrittenMemory(
                memory_key="m99",
                uploads=[
                    WrittenUpload(caption="x", notes="y", photo_prompt="z", voice_script=None)
                ],
            )
        ]
    )
    replies = iter([(bad, {"input": 10, "output": 10}), (good, {"input": 10, "output": 10})])
    log = write_dataset(
        one,
        labels,
        config,
        tmp_path,
        fake_embed,
        mock=False,
        llm=lambda spec, feedback: next(replies),
        model="fake-model",
        yes=True,
    )
    assert log.families[0].status == "ok" and log.families[0].attempts == 2
    assert "wrong uploads" in log.families[0].problems[0][0]
    assert log.model == "fake-model" and log.writer == "llm"


def test_cost_guard_blocks_without_yes():
    guard("test", 0.5, 1.0, yes=False)  # under the limit: fine
    with pytest.raises(CostGuardError):
        guard("test", 5.0, 1.0, yes=False)
    guard("test", 5.0, 1.0, yes=True)


def test_real_writing_over_the_limit_stops_before_any_call(v2_plan, tmp_path):
    config, plan, _, labels = v2_plan
    cheap = config.model_copy(update={"max_cost_usd": 0.0})

    def llm(spec, feedback):
        raise AssertionError("no call may happen before the guard")

    with pytest.raises(CostGuardError):
        write_dataset(plan, labels, cheap, tmp_path, fake_embed, mock=False, llm=llm)


def test_real_media_over_the_limit_stops_before_any_call(ci_dataset, ci_config, tmp_path):
    import shutil

    out, _ = ci_dataset
    shutil.copytree(out / "families", tmp_path / "families")
    for photo in (tmp_path / "families").rglob("*_photo.jpg"):
        photo.unlink()
    settings = GeneratorSettings(
        mock_models=False, openai_api_key="test", image_gen_model="img", tts_model="tts"
    )

    class NoCalls:
        def __getattr__(self, name):
            raise AssertionError("no call may happen before the guard")

    with pytest.raises(CostGuardError):
        make_media(tmp_path, settings, ci_config.prices, 0.01, client=NoCalls())


def test_real_media_with_yes_calls_image_and_tts(ci_dataset, ci_config, tmp_path):
    import base64
    import io
    import shutil

    from PIL import Image

    out, _ = ci_dataset
    shutil.copytree(out / "families", tmp_path / "families")
    for media in (tmp_path / "families").rglob("media/*"):
        if not media.name.endswith(".script.txt"):
            media.unlink()
    png = io.BytesIO()
    Image.new("RGB", (1024, 1024), "white").save(png, "PNG")
    image = SimpleNamespace(
        data=[SimpleNamespace(b64_json=base64.b64encode(png.getvalue()).decode())]
    )
    calls = {"images": [], "speech": []}
    client = SimpleNamespace(
        images=SimpleNamespace(generate=lambda **kw: calls["images"].append(kw) or image),
        audio=SimpleNamespace(
            speech=SimpleNamespace(
                create=lambda **kw: calls["speech"].append(kw) or SimpleNamespace(content=b"mp3")
            )
        ),
    )
    settings = GeneratorSettings(
        mock_models=False, openai_api_key="test", image_gen_model="img", tts_model="tts"
    )
    counts = make_media(tmp_path, settings, ci_config.prices, 0.0, yes=True, client=client)
    assert counts["photos"] == len(calls["images"]) > 0
    assert counts["voice_notes"] == len(calls["speech"]) > 0
    assert {c["size"] for c in calls["images"]} == {"1024x1024"}
    assert {c["quality"] for c in calls["images"]} == {"medium"}
    planned_voices = {
        p["voice"]
        for f in (tmp_path / "families").glob("*/family.json")
        for p in json.loads(f.read_text())["people"]
    }
    assert {c["voice"] for c in calls["speech"]} <= planned_voices
    assert counts["actual_usd"] > 0


def test_ground_truth_strength_follows_the_rule(ci_dataset):
    """Every truth record names a known rule and keeps baseline_strength in [0.05, 0.98]."""
    _, truth = ci_dataset
    for path in truth.glob("gen-*.json"):
        record = json.loads(path.read_text())
        assert record["forgetting_rule"] in ("exponential", "power_law", "retrograde_gradient")
        assert all(0.05 <= m["baseline_strength"] <= 0.98 for m in record["memories"].values())


def test_real_media_runs_concurrently_and_survives_a_failed_call(ci_dataset, ci_config, tmp_path):
    import base64
    import io
    import shutil
    import threading

    from PIL import Image

    out, _ = ci_dataset
    shutil.copytree(out / "families", tmp_path / "families")
    for photo in (tmp_path / "families").rglob("*_photo.jpg"):
        photo.unlink()
    png = io.BytesIO()
    Image.new("RGB", (64, 64), "white").save(png, "PNG")
    image = SimpleNamespace(
        data=[SimpleNamespace(b64_json=base64.b64encode(png.getvalue()).decode())]
    )
    lock, calls, threads = threading.Lock(), [], set()

    def generate(**kw):
        with lock:
            calls.append(kw)
            threads.add(threading.get_ident())
            first = len(calls) == 1
        if first:
            raise RuntimeError("simulated API error")
        return image

    client = SimpleNamespace(images=SimpleNamespace(generate=generate))
    settings = GeneratorSettings(
        mock_models=False, openai_api_key="test", image_gen_model="img", tts_model="tts"
    )
    counts = make_media(tmp_path, settings, ci_config.prices, 5.0, client=client, workers=4)
    photos = list((tmp_path / "families").rglob("*_photo.jpg"))
    assert counts["failed"] == 1 and counts["photos"] == len(calls) - 1 == len(photos)
    assert not list((tmp_path / "families").rglob("*.part"))  # no half-written files
    # A re-run fills only the one missing photo.
    counts = make_media(tmp_path, settings, ci_config.prices, 5.0, client=client, workers=4)
    assert counts["photos"] == 1 and counts["failed"] == 0
