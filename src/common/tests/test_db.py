"""The db helpers refuse queries that are not scoped by family_id."""

import pytest

from reminisce_common import db
from reminisce_common.testing import database_available, reset_test_database


class FakeConn:
    """Records the SQL it is asked to run instead of talking to Postgres."""

    def __init__(self):
        self.calls = []

    def execute(self, sql, params):
        self.calls.append((sql, params))
        return self

    def fetchall(self):
        return []


def test_unscoped_query_is_rejected():
    with pytest.raises(ValueError, match="family_id"):
        db.fetch_all(FakeConn(), "SELECT * FROM memory_events", family_id="fam-a")


def test_scoped_query_passes_family_id():
    conn = FakeConn()
    db.fetch_all(conn, "SELECT * FROM people WHERE family_id = %(family_id)s", family_id="fam-a")
    assert conn.calls[0][1] == {"family_id": "fam-a"}


@pytest.mark.integration
def test_round_trip_against_postgres(settings):
    if not database_available(settings):
        pytest.skip("Postgres not reachable (run `docker compose up -d postgres`)")
    reset_test_database(settings)
    with db.connect(settings) as conn:
        db.execute_global(
            conn, "INSERT INTO families (id, name) VALUES (%(id)s, %(n)s)", id="fam-a", n="A"
        )
        db.execute_global(
            conn, "INSERT INTO families (id, name) VALUES (%(id)s, %(n)s)", id="fam-b", n="B"
        )
        db.lock_family(conn, "fam-a")
        rows = db.fetch_all(
            conn, "SELECT id FROM families WHERE id = %(family_id)s", family_id="fam-a"
        )
    assert [r["id"] for r in rows] == ["fam-a"]


def test_reset_refuses_non_test_database(settings, monkeypatch):
    monkeypatch.setattr(settings, "postgres_db", "reminisce")
    with pytest.raises(RuntimeError):
        reset_test_database(settings)
