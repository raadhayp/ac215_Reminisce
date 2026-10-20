"""End to end: the collector registers the synthetic data in Postgres, idempotently."""

import pytest

from reminisce_common import db
from reminisce_common.testing import database_available, reset_test_database


@pytest.mark.integration
def test_collector_registers_everything_once(settings):
    if not database_available(settings):
        pytest.skip("Postgres not reachable (run `docker compose up -d postgres`)")
    reset_test_database(settings)
    import main

    assert main.run() == 0
    assert main.run() == 0  # second run registers nothing new
    with db.connect(settings) as conn:
        runs = db.fetch_all_global(conn, "SELECT * FROM pipeline_runs ORDER BY started_at")
        items = db.fetch_all_global(conn, "SELECT kind, status FROM media_items")
        people = db.fetch_all_global(conn, "SELECT * FROM people")
    assert len(runs) == 2
    assert runs[0]["counts"]["new_items"] == len(items)
    assert runs[1]["counts"]["new_items"] == 0
    assert runs[0]["data_version"].startswith("syn-")
    assert {i["kind"] for i in items} == {"photo", "audio"}
    assert all(i["status"] == "pending" for i in items)
    assert sum(p["is_focal"] for p in people) == 3


def test_validation_failure_exits_1(settings, monkeypatch):
    import main
    import validate

    def fail(_):
        raise validate.DataValidationError("bad data")

    monkeypatch.setattr(main, "validate_all", fail)
    assert main.run() == 1
