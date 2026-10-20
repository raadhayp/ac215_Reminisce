"""Shared FastAPI dependencies: a pooled DB connection and family ownership checks."""

import uuid
from collections.abc import Iterator

import psycopg
from fastapi import Depends, HTTPException, Request

import queries


def get_conn(request: Request) -> Iterator[psycopg.Connection]:
    """One pooled connection per request (committed at the end, rolled back on error)."""
    with request.app.state.pool.connection() as conn:
        yield conn


def require_family(family_id: str, conn: psycopg.Connection = Depends(get_conn)) -> str:
    """404 unless the family exists. Used by every /families/{family_id}/... route."""
    if not queries.family_exists(conn, family_id):
        raise HTTPException(status_code=404, detail="family not found")
    return family_id


def parse_uuid(value: str, what: str = "resource") -> str:
    """404 (not 500) for ids that are not UUIDs."""
    try:
        return str(uuid.UUID(value))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=f"{what} not found") from exc
