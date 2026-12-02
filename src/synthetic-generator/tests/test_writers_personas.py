"""Multi-provider writers (recorded responses, no network), fallback, personas, style check."""

import json
from types import SimpleNamespace

import pytest
from conftest import CONFIGS, fake_embed

from generator import checks, llm_writer
from generator.config import config_hash, load_config
from generator.media import make_media
from generator.personas import TRAITS, describe
from generator.plan import build_plan
from generator.settings import GeneratorSettings
from generator.specs import WrittenFamily
from generator.template_writer import write_family as template_family
from generator.write import write_dataset, write_estimate
from generator.writers import anthropic_writer, gemini_writer, openai_writer


@pytest.fixture(scope="module")
def v3_plan():
    """The real v3 plan (300 families; planning makes no calls and takes about a second)."""
    config = load_config(CONFIGS / "v3.yaml")
    return config, *build_plan(config, config_hash(CONFIGS / "v3.yaml"))


def _written(config, spec) -> WrittenFamily:
    return template_family(spec, config.seed, 0)


# Each provider: the official SDK's structured-output call, faked with a recorded response.


def test_openai_writer_uses_responses_parse(v3_plan):
    config, plan, _, _ = v3_plan
    spec, calls = plan.families[0], []

    def parse(**kw):
        calls.append(kw)
        return SimpleNamespace(
            output_parsed=_written(config, spec),
            usage=SimpleNamespace(input_tokens=10, output_tokens=20),
            model="gpt-x",
            id="resp_1",
        )

    reply = openai_writer.call(
        SimpleNamespace(responses=SimpleNamespace(parse=parse)), "gpt-x", "i", "t"
    )
    assert calls[0]["text_format"] is WrittenFamily and calls[0]["model"] == "gpt-x"
    assert (reply.input_tokens, reply.output_tokens, reply.model) == (10, 20, "gpt-x")


def test_anthropic_writer_uses_messages_parse(v3_plan):
    config, plan, _, _ = v3_plan
    spec, calls = plan.families[0], []

    def parse(**kw):
        calls.append(kw)
        return SimpleNamespace(
            parsed_output=_written(config, spec),
            stop_reason="end_turn",
            usage=SimpleNamespace(input_tokens=11, output_tokens=22),
            model="claude-x",
            id="msg_1",
        )

    client = SimpleNamespace(messages=SimpleNamespace(parse=parse))
    reply = anthropic_writer.call(client, "claude-x", "rules", "plan")
    call = calls[0]
    assert call["output_format"] is WrittenFamily and call["system"] == "rules"
    assert call["messages"] == [{"role": "user", "content": "plan"}]
    assert reply.written == _written(config, spec) and reply.output_tokens == 22

    def cut_off(**kw):
        return SimpleNamespace(parsed_output=None, stop_reason="max_tokens")

    with pytest.raises(ValueError, match="max_tokens"):
        anthropic_writer.call(SimpleNamespace(messages=SimpleNamespace(parse=cut_off)), "m", "", "")


def test_gemini_writer_uses_a_response_schema_and_counts_thinking(v3_plan):
    config, plan, _, _ = v3_plan
    spec, calls = plan.families[0], []
    text = _written(config, spec).model_dump_json()

    def generate_content(**kw):
        calls.append(kw)
        return SimpleNamespace(
            text=text,
            usage_metadata=SimpleNamespace(
                prompt_token_count=30, candidates_token_count=40, thoughts_token_count=5
            ),
            model_version="gemini-x",
            response_id="r1",
        )

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    reply = gemini_writer.call(client, "gemini-x", "rules", "plan")
    config_ = calls[0]["config"]
    assert config_.response_schema is WrittenFamily
    assert config_.response_mime_type == "application/json"
    assert config_.system_instruction == "rules"
    assert reply.output_tokens == 45  # thinking tokens are billed as output
    assert reply.written == _written(config, spec)


def test_gemini_client_prefers_vertex_and_needs_a_project():
    settings = GeneratorSettings(gcp_project="", gemini_api_key="")
    with pytest.raises(RuntimeError, match="GCP_PROJECT"):
        gemini_writer.client(settings)


def test_settings_pick_models_and_credentials_per_provider():
    s = GeneratorSettings(
        openai_api_key="k",
        generator_model="old-openai",
        anthropic_api_key="",
        generator_model_anthropic="claude-x",
        gcp_project="p",
        generator_model_gemini="gemini-x",
    )
    assert s.writer_model("openai") == "old-openai"  # GENERATOR_MODEL still works
    assert s.has_credentials("openai") and s.has_credentials("gemini")
    assert not s.has_credentials("anthropic")  # model set, no key


# Planning: writers and personas are style only and seeded.


def test_v3_plan_draws_writers_and_personas_without_changing_facts(v3_plan):
    config, plan, _, labels = v3_plan
    writers = [f.writer for f in plan.families]
    assert {w: writers.count(w) for w in set(writers)} == {
        "openai": 100,
        "anthropic": 100,
        "gemini": 100,
    }
    for family in plan.families[:20]:
        uploaders = {u.uploader for m in family.memories for u in m.uploads}
        assert set(family.personas) == uploaders
        for persona in family.personas.values():
            assert set(persona) == set(config.personas)
            assert all(persona[t] in TRAITS[t] for t in persona)
    # The same config without writer_mix/personas plans exactly the same facts.
    plain = config.model_copy(update={"writer_mix": {}, "personas": {}})
    plan2, _, labels2 = build_plan(plain, "x")
    strip = {"writer", "personas"}
    assert [f.model_dump(exclude=strip) for f in plan.families] == [
        f.model_dump(exclude=strip) for f in plan2.families
    ]
    assert labels == labels2


def test_personas_reach_the_prompt_as_style_sentences(v3_plan):
    _, plan, _, _ = v3_plan
    spec = plan.families[0]
    text = json.loads(llm_writer.prompt_input(spec, []))
    name, persona = next(iter(spec.personas.items()))
    assert text["personas"][name] == describe(persona)
    assert "writer" not in text and "family_id" not in text
    assert "Personas change style only" in llm_writer.instructions_for(spec)
    no_style = spec.model_copy(update={"personas": {}, "writer": None})
    assert "persona" not in llm_writer.instructions_for(no_style).lower()


# Writing: fallback, API errors, credentials, concurrency, metadata.


def _one_family_plan(plan, writer):
    spec = next(f for f in plan.families if f.writer == writer)
    return plan.model_copy(update={"families": [spec]})


def test_provider_failing_twice_falls_back_to_openai(v3_plan, tmp_path):
    config, plan, _, labels = v3_plan
    one = _one_family_plan(plan, "gemini")
    good = _written(config, one.families[0])
    seen = []

    def llm(spec, feedback, provider):
        seen.append(provider)
        if provider == "gemini":
            raise RuntimeError("503 from the provider")
        return good, {"input": 100, "output": 200, "model": "gpt-x"}

    log = write_dataset(one, labels, config, tmp_path, fake_embed, mock=False, llm=llm, yes=True)
    entry = log.families[0]
    assert seen == ["gemini", "gemini", "openai"]
    assert entry.status == "ok" and entry.writer == "openai" and entry.planned_writer == "gemini"
    assert "gemini failed 2 times" in entry.fallback
    assert all("[api] gemini" in p[0] for p in entry.problems)
    family = json.loads((tmp_path / "families" / entry.family_id / "family.json").read_text())
    assert family["generator"] == {"writer": "openai", "model": "gpt-x"}
    assert entry.cost_usd == pytest.approx((100 * 0.10 + 200 * 0.50) / 1e6)


def test_provider_without_credentials_goes_to_the_fallback(v3_plan, tmp_path):
    config, plan, _, labels = v3_plan
    one = _one_family_plan(plan, "anthropic")
    good = _written(config, one.families[0])
    seen = []

    def llm(spec, feedback, provider):
        seen.append(provider)
        return good, {"input": 1, "output": 1, "model": "gpt-x"}

    log = write_dataset(
        one,
        labels,
        config,
        tmp_path,
        fake_embed,
        mock=False,
        llm=llm,
        yes=True,
        providers={"openai"},
    )
    assert seen == ["openai"] and log.families[0].fallback == "no credentials for anthropic"


def test_api_errors_do_not_abort_a_concurrent_run(v3_plan, tmp_path):
    config, plan, _, labels = v3_plan
    some = plan.model_copy(update={"families": plan.families[:6]})

    def llm(spec, feedback, provider):
        if spec.family_id == some.families[0].family_id:
            raise RuntimeError("always down")
        return _written(config, spec), {"input": 1, "output": 1, "model": "m"}

    log = write_dataset(
        some, labels, config, tmp_path, fake_embed, mock=False, llm=llm, yes=True, workers=3
    )
    assert [f.family_id for f in log.families] == [f.family_id for f in some.families]
    assert log.families[0].status == "dropped"
    assert sum(f.status == "ok" for f in log.families) >= 4  # the others are written


def test_estimate_is_per_provider_and_moves_missing_ones_to_the_fallback(v3_plan):
    config, plan, _, _ = v3_plan
    full = write_estimate(plan, config)
    assert set(full) == {"openai", "anthropic", "gemini"}
    assert full["gemini"] > full["openai"]  # Gemini Flash is the dearest of the three
    only_openai = write_estimate(plan, config, {"openai"})
    assert set(only_openai) == {"openai"} and only_openai["openai"] > full["openai"]


def test_placeholder_media_never_calls_an_api(ci_dataset, tmp_path):
    import shutil

    out, _ = ci_dataset
    shutil.copytree(out / "families", tmp_path / "families")
    for media in (tmp_path / "families").rglob("media/*"):
        media.unlink()

    class NoCalls:
        def __getattr__(self, name):
            raise AssertionError("placeholder media must not call an API")

    settings = GeneratorSettings(mock_models=False, openai_api_key="test")
    counts = make_media(tmp_path, settings, None, 0.0, client=NoCalls(), placeholder=True)
    assert counts["photos"] > 0 and counts["estimate_usd"] == 0.0


# The style-diversity check.


def test_style_metrics_and_diversity_check(ci_config):
    short = ["one two three four five"] * 40
    long = [" ".join(f"w{i}" for i in range(60))] * 40
    assert checks.style_metrics(short)["mean_words"] == 5
    assert checks.style_metrics(long)["sttr"] == 0.6  # 60 distinct words per 100-word window
    config = ci_config.model_copy(
        update={
            "validation": ci_config.validation.model_copy(
                update={"min_length_cv": 0.3, "min_families_for_rates": 1}
            )
        }
    )
    good = {"all": {"all": short + long}, "verbosity": {"terse": short, "expansive": long}}
    assert checks.style_diversity_problems(good, 20, config)[0] == []
    flat = {"all": {"all": long}, "verbosity": {"terse": long, "expansive": long}}
    problems = checks.style_diversity_problems(flat, 20, config)[0]
    assert any("cv" in p for p in problems) and any("terse" in p for p in problems)
    assert checks.style_diversity_problems(flat, 2, ci_config)[0] == [checks.SKIPPED]


def test_v3_plan_never_dates_a_memory_before_someone_in_it_was_born(v3_plan):
    """Decade dates and shifted hard-case dates once put people in memories before birth."""
    from reminisce_common.dates import year_of

    _, plan, _, _ = v3_plan
    for family in plan.families:
        births = {}
        for p in family.people:
            births[p.name.split()[0]] = births[p.nickname] = p.birth_year
        for memory in family.memories:
            for up in memory.uploads:
                if up.approx_date:
                    for name in up.people_mentioned:
                        assert births[name] <= year_of(up.approx_date), (family.family_id, name)
