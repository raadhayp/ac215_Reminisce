"""Settings come only from the environment and fail fast when something is missing."""

import pytest
from pydantic import ValidationError

from reminisce_common.config import Settings


def test_settings_read_from_env(monkeypatch):
    monkeypatch.setenv("VLM_MODEL", "some-vlm")
    assert Settings().vlm_model == "some-vlm"


def test_missing_required_setting_fails(monkeypatch):
    monkeypatch.delenv("POSTGRES_HOST")
    with pytest.raises(ValidationError):
        Settings()


def test_conninfo_and_model_versions(settings):
    assert f"dbname={settings.postgres_db}" in settings.conninfo()
    assert settings.model_versions()["embedding"] == settings.embedding_model


def test_synthetic_sets_parsing(monkeypatch):
    monkeypatch.setenv("SYNTHETIC_SETS", "seed, generated")
    assert Settings().synthetic_set_names() == {"seed", "generated"}
    monkeypatch.setenv("SYNTHETIC_SETS", "seed,genrated")
    with pytest.raises(ValueError, match="genrated"):
        Settings().synthetic_set_names()
