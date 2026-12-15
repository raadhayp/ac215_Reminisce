"""End to end: the collector registers the synthetic data in Postgres, idempotently."""

import pytest

from reminisce_common import db
from reminisce_common.testing import require_database, reset_test_database


@pytest.mark.integration
def test_collector_registers_everything_once(settings):
    require_database(settings)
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
    assert runs[0]["data_version"].endswith("+gen-none+real-none")
    assert {i["kind"] for i in items} == {"photo", "audio"}
    assert all(i["status"] == "pending" for i in items)
    assert sum(p["is_focal"] for p in people) == 3


def test_rerunning_the_collector_never_requeues_a_processed_item(settings):
    """Data integrity (c): only `failed` items go back to pending, so a processed upload is
    never processed again (which would add a second copy of its facts next to reviewed ones)."""
    require_database(settings)
    reset_test_database(settings)
    import main

    assert main.run() == 0
    with db.connect(settings) as conn:
        db.execute_global(conn, "UPDATE media_items SET status = 'done'")
        db.execute_global(
            conn,
            """UPDATE media_items SET status = 'failed', error = 'boom'
               WHERE id = (SELECT id FROM media_items ORDER BY created_at LIMIT 1)""",
        )
    assert main.run() == 0
    with db.connect(settings) as conn:
        items = db.fetch_all_global(conn, "SELECT status, error FROM media_items")
    assert sorted(i["status"] for i in items) == ["done"] * (len(items) - 1) + ["pending"]
    assert all(i["error"] is None for i in items)


@pytest.mark.integration
def test_generated_set_loads_only_when_requested(settings, generated_dataset, monkeypatch):
    require_database(settings)
    reset_test_database(settings)
    import main
    from reminisce_common.config import get_settings

    monkeypatch.setenv("SYNTHETIC_SETS", "seed,generated")
    get_settings.cache_clear()
    try:
        assert main.run() == 0
    finally:
        get_settings.cache_clear()
    with db.connect(settings) as conn:
        [run] = db.fetch_all_global(conn, "SELECT * FROM pipeline_runs")
        sources = db.fetch_all_global(
            conn, "SELECT DISTINCT family_id, source FROM media_items ORDER BY family_id"
        )
    assert "+gen-none+" not in run["data_version"]
    assert run["counts"]["generated_families"] == 1
    assert {"family_id": "gen-t-001", "source": "generated"} in sources
    assert {"family_id": "fam-marsh", "source": "synthetic"} in sources


def test_validation_failure_exits_1(settings, monkeypatch):
    import main
    from reminisce_common import validation

    def fail(_):
        raise validation.DataValidationError("bad data")

    monkeypatch.setattr(main, "validate_all", fail)
    assert main.run() == 1
