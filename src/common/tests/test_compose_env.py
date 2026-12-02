"""docker-compose.yml gives each container only the settings it needs, with the
.env.example defaults (compose cannot read .env.example itself, so this keeps them in sync)."""

import re

import pytest
import yaml

from reminisce_common.config import Settings
from reminisce_common.testing import env_example, repo_root

PIPELINE = ("data-collector", "data-processor", "api-service")
CALLS_OPENAI = {"api-service", "data-processor", "synthetic-generator"}  # api-service: Ask


@pytest.fixture(scope="module")
def compose():
    return yaml.safe_load((repo_root() / "docker-compose.yml").read_text())


def test_compose_defaults_match_env_example():
    text = (repo_root() / "docker-compose.yml").read_text()
    defaults = env_example()
    pairs = re.findall(r"\$\{([A-Z_]+):-([^}]*)\}", text)
    assert pairs
    for name, default in pairs:
        if name in defaults:
            assert default == defaults[name], f"{name}: compose {default!r} vs .env.example"


def test_only_services_that_call_openai_get_the_key(compose):
    for name, service in compose["services"].items():
        has_key = "OPENAI_API_KEY" in (service.get("environment") or {})
        assert has_key == (name in CALLS_OPENAI), name


def test_postgres_and_frontend_get_only_what_they_need(compose):
    services = compose["services"]
    assert set(services["postgres"]["environment"]) == {
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "POSTGRES_DB",
    }
    assert set(services["frontend"]["environment"]) == {"API_UPSTREAM"}
    assert all("env_file" not in s for s in services.values())


def test_pipeline_services_get_every_required_setting(compose):
    required = {
        name.upper() for name, field in Settings.model_fields.items() if field.is_required()
    }
    for name in PIPELINE:
        missing = required - set(compose["services"][name]["environment"])
        assert not missing, f"{name} is missing {sorted(missing)}"
