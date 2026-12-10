"""Simulator fixtures: test env defaults, a tiny fake family on disk, and a test database."""

import json
import tempfile
from pathlib import Path

import pytest

from reminisce_common.testing import apply_test_env


def pytest_configure(config):
    """Apply test defaults before any module reads settings."""
    apply_test_env(Path(tempfile.mkdtemp(prefix="reminisce-simulator-")))


def write_family(root: Path, family_id: str = "fam-tiny", rule: str = "exponential") -> tuple:
    """Write a two-memory family.json and its fake ground truth under root; return both dirs."""
    syn, truth = root / "synthetic", root / "truth"
    family = {
        "family_id": family_id,
        "people": [
            {"name": "May Lee", "relationship": "self", "birth_year": 1950, "is_focal": True},
            {"name": "Ann Lee", "relationship": "daughter", "birth_year": 1975},
        ],
        "memories": [
            {
                "memory_key": key,
                "uploads": [
                    {"approx_date": date, "people_mentioned": ["Ann Lee"], "emotional_weight": 4}
                ],
            }
            for key, date in (("m1", "1960-07"), ("m2", "1990"))
        ],
    }
    truth_doc = {
        "profile": "mild",
        "severity": 0.3,
        "decline_rate_per_month": 0.01,
        "day_to_day_variability": 0.1,
        "forgetting_rule": rule,
        "hint_benefit_per_level": 0.12,
        "memories": {"m1": {"baseline_strength": 0.8}, "m2": {"baseline_strength": 0.4}},
    }
    (syn / "families" / family_id).mkdir(parents=True, exist_ok=True)
    (syn / "families" / family_id / "family.json").write_text(json.dumps(family))
    truth.mkdir(parents=True, exist_ok=True)
    (truth / f"{family_id}.json").write_text(json.dumps(truth_doc))
    return syn, truth


@pytest.fixture
def tiny_family(tmp_path):
    """(synthetic_dir, truth_dir) holding one fake two-memory family."""
    return write_family(tmp_path)


@pytest.fixture
def test_db():
    """A freshly reset reminisce_test database (skips if Postgres is not running)."""
    from reminisce_common.config import get_settings
    from reminisce_common.testing import require_database, reset_test_database

    get_settings.cache_clear()
    settings = get_settings()
    require_database(settings)
    reset_test_database(settings)
    return settings
