"""Processor fixtures: test env defaults (mock models), settings, and a test database."""

import tempfile
from pathlib import Path

import pytest

from reminisce_common.testing import apply_test_env

FIXTURES = Path(__file__).parent / "fixtures"


def pytest_configure(config):
    """Apply test defaults before any module reads settings."""
    apply_test_env(Path(tempfile.mkdtemp(prefix="reminisce-processor-")))


@pytest.fixture
def settings():
    from reminisce_common.config import get_settings

    get_settings.cache_clear()
    return get_settings()


@pytest.fixture
def test_db(settings):
    """A freshly reset reminisce_test database (skips if Postgres is not running)."""
    from reminisce_common.testing import require_database, reset_test_database

    require_database(settings)
    reset_test_database(settings)
    return settings
