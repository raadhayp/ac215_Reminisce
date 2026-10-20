"""Common-package fixtures: test env defaults and (optionally) a fresh test database."""

import pytest

from reminisce_common.testing import apply_test_env


def pytest_configure(config):
    """Apply test defaults before any module reads settings."""
    import tempfile
    from pathlib import Path

    apply_test_env(Path(tempfile.mkdtemp(prefix="reminisce-common-")))


@pytest.fixture
def settings():
    """Fresh settings for each test (bypasses the per-process cache)."""
    from reminisce_common.config import Settings

    return Settings()
