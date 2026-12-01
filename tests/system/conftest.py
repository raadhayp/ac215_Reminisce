"""System tests: the full HTTP flow against a running stack (`make run`, then `make test-system`).

Every test here is marked `system` and skipped unless SYSTEM_BASE_URL (the api-service base URL,
e.g. http://localhost:8000) is set, so a plain pytest run never needs the stack.
"""

import os

import httpx
import pytest

BASE_URL = os.environ.get("SYSTEM_BASE_URL", "")


def pytest_configure(config):
    config.addinivalue_line("markers", "system: needs the running stack (SYSTEM_BASE_URL)")


def pytest_collection_modifyitems(config, items):
    for item in items:
        item.add_marker(pytest.mark.system)
        if not BASE_URL:
            item.add_marker(pytest.mark.skip(reason="set SYSTEM_BASE_URL to the running API"))


@pytest.fixture(scope="session")
def api():
    """An HTTP client for the running api-service."""
    with httpx.Client(base_url=BASE_URL, timeout=30) as client:
        yield client
