"""Shared FastAPI dependencies: a pooled DB connection, the logged-in account, family access.

Access to a family (require_family, on every /families/{family_id}/... route):
- a demo family (families.is_private false: the seed and synthetic families) is readable by
  anyone, logged in or not;
- a private family (created by an account, auth.py) is visible only to its members; anyone
  else gets 404, the same as for a family that does not exist, so its existence is not leaked.
Writes (refuse_in_public_demo): with PUBLIC_DEMO=true, only members of a private family may
write to it; demo families stay read-only in the cloud.
"""

import hashlib
import uuid
from collections.abc import Iterator

import psycopg
from fastapi import Depends, HTTPException, Request

import queries
from reminisce_common.config import get_settings

PUBLIC_DEMO_MESSAGE = (
    "This is the public demo: the sample families are read-only. Sign up and create your own "
    "family to upload, or run Reminisce locally (make run)."
)


def session_cookie() -> str:
    """The session cookie's name. Over HTTPS it carries the __Host- prefix, so browsers refuse
    it unless it is Secure, host-only and Path=/: a page on another *.sslip.io host cannot
    plant its own session cookie for this site (sslip.io is not a public suffix)."""
    secure = get_settings().session_cookie_secure
    return "__Host-reminisce_session" if secure else "reminisce_session"


def get_conn(request: Request) -> Iterator[psycopg.Connection]:
    """One pooled connection per request (committed at the end, rolled back on error).

    Routes take it with scope="function" so the commit happens before the response is sent;
    FastAPI's default would commit after, and a client's next request could miss the write.
    """
    with request.app.state.pool.connection() as conn:
        yield conn


def token_hash(token: str) -> str:
    """What the sessions table stores instead of the session token itself."""
    return hashlib.sha256(token.encode()).hexdigest()


def current_account(
    request: Request, conn: psycopg.Connection = Depends(get_conn, scope="function")
) -> dict | None:
    """The account of this request's session cookie, or None (not logged in or expired)."""
    token = request.cookies.get(session_cookie())
    if not token:
        return None
    return queries.account_for_session(conn, token_hash(token))


def require_family(
    family_id: str,
    account: dict | None = Depends(current_account),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
) -> str:
    """404 unless the family exists and this caller may see it (see the module docstring).

    Used by every /families/{family_id}/... route.
    """
    access = queries.family_access(conn, family_id, account["id"] if account else None)
    if access is None or (access["private"] and not access["member"]):
        raise HTTPException(status_code=404, detail="family not found")
    return family_id


def parse_uuid(value: str, what: str) -> str:
    """404 (not 500) for ids that are not UUIDs."""
    try:
        return str(uuid.UUID(value))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=f"{what} not found") from exc


def refuse_in_public_demo(
    family_id: str = Depends(require_family),
    account: dict | None = Depends(current_account),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
) -> None:
    """403 when PUBLIC_DEMO=true, unless the caller is a member of this (private) family.

    So strangers cannot write into the cloud database, while a family that signed up can
    upload and review its own memories there. require_family runs first, so a private family
    the caller cannot see is a 404 here too, never a 403 that would reveal it exists.
    """
    if not get_settings().public_demo:
        return
    access = queries.family_access(conn, family_id, account["id"] if account else None)
    if access is None or not access["member"]:
        raise HTTPException(status_code=403, detail=PUBLIC_DEMO_MESSAGE)
