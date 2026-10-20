"""Postgres access with plain SQL (psycopg 3, no ORM).

Family isolation is enforced here: the `fetch_*` / `execute` helpers take `family_id` as a
required keyword argument and refuse SQL that does not use the `%(family_id)s` parameter.
A query that forgets the family filter fails loudly in development instead of leaking
another family's memories.

The few queries that are legitimately global (the family list, pipeline runs, the
processor's queue of pending items) use the explicitly named `*_global` helpers, so they
are easy to find and review.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from reminisce_common.config import Settings, get_settings

FAMILY_PARAM = "%(family_id)s"


def _configure(conn: psycopg.Connection) -> None:
    """Return rows as dicts and teach psycopg the pgvector `vector` type."""
    conn.row_factory = dict_row
    register_vector(conn)


@contextmanager
def connect(settings: Settings | None = None) -> Iterator[psycopg.Connection]:
    """Open one connection; commits on success, rolls back on error, always closes."""
    settings = settings or get_settings()
    with psycopg.connect(settings.conninfo()) as conn:
        _configure(conn)
        yield conn


def make_pool(settings: Settings | None = None, max_size: int = 10) -> ConnectionPool:
    """A connection pool for a long-running web service (api-service, data-processor)."""
    settings = settings or get_settings()
    return ConnectionPool(
        settings.conninfo(), min_size=1, max_size=max_size, configure=_configure, open=True
    )


def _require_family_scope(sql: str) -> None:
    """Reject SQL that is not filtered by family_id."""
    if FAMILY_PARAM not in sql:
        raise ValueError("Family-scoped query must use the %(family_id)s parameter")


def fetch_all(conn: psycopg.Connection, sql: str, *, family_id: str, **params: Any) -> list[dict]:
    """Run a family-scoped SELECT and return every row."""
    _require_family_scope(sql)
    return conn.execute(sql, {"family_id": family_id, **params}).fetchall()


def fetch_one(conn: psycopg.Connection, sql: str, *, family_id: str, **params: Any) -> dict | None:
    """Run a family-scoped SELECT and return the first row (or None)."""
    _require_family_scope(sql)
    return conn.execute(sql, {"family_id": family_id, **params}).fetchone()


def execute(conn: psycopg.Connection, sql: str, *, family_id: str, **params: Any) -> dict | None:
    """Run a family-scoped INSERT/UPDATE/DELETE; returns the RETURNING row if there is one."""
    _require_family_scope(sql)
    cur = conn.execute(sql, {"family_id": family_id, **params})
    return cur.fetchone() if cur.description else None


def fetch_all_global(conn: psycopg.Connection, sql: str, **params: Any) -> list[dict]:
    """SELECT across families. Only for non-family data (runs, family list, work queue)."""
    return conn.execute(sql, params).fetchall()


def fetch_one_global(conn: psycopg.Connection, sql: str, **params: Any) -> dict | None:
    """Single-row variant of fetch_all_global."""
    return conn.execute(sql, params).fetchone()


def execute_global(conn: psycopg.Connection, sql: str, **params: Any) -> dict | None:
    """Write that is not tied to one family (pipeline_runs, families, status of a work item)."""
    cur = conn.execute(sql, params)
    return cur.fetchone() if cur.description else None


def lock_family(conn: psycopg.Connection, family_id: str) -> None:
    """Serialize graph writes per family until the current transaction ends.

    Uses a Postgres advisory lock, so it also works when several processor replicas run
    (Milestone 5) — two uploads for the same family never link events at the same time.
    """
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%(family_id)s))", {"family_id": family_id})
