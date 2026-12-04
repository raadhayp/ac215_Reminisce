"""Shared FastAPI dependencies: a pooled DB connection and family ownership checks."""

import uuid
from collections.abc import Iterator

import psycopg
from fastapi import Depends, HTTPException, Request

import queries
from reminisce_common.config import get_settings

PUBLIC_DEMO_MESSAGE = (
    "This is the public demo: it shows synthetic families only, and adding or changing data "
    "is turned off. Run Reminisce locally (make run) to upload."
)


def get_conn(request: Request) -> Iterator[psycopg.Connection]:
    """One pooled connection per request (committed at the end, rolled back on error).

    Routes take it with scope="function" so the commit happens before the response is sent;
    FastAPI's default would commit after, and a client's next request could miss the write.
    """
    with request.app.state.pool.connection() as conn:
        yield conn


def require_family(
    family_id: str, conn: psycopg.Connection = Depends(get_conn, scope="function")
) -> str:
    """404 unless the family exists. Used by every /families/{family_id}/... route."""
    if not queries.family_exists(conn, family_id):
        raise HTTPException(status_code=404, detail="family not found")
    return family_id


def parse_uuid(value: str, what: str) -> str:
    """404 (not 500) for ids that are not UUIDs."""
    try:
        return str(uuid.UUID(value))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=f"{what} not found") from exc


def refuse_in_public_demo() -> None:
    """403 when PUBLIC_DEMO=true, so strangers cannot write data into the cloud database."""
    if get_settings().public_demo:
        raise HTTPException(status_code=403, detail=PUBLIC_DEMO_MESSAGE)
