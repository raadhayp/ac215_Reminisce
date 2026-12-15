"""Accounts, login sessions and private families (Milestone 5).

    POST /auth/signup        create an account and log in
    POST /auth/login         log in (sets the session cookie)
    POST /auth/logout        end the session (deletes it server-side)
    GET  /auth/me            the logged-in account and its families, or null
    POST /families           create a private family; the caller becomes its owner
    POST /families/{id}/members   the owner adds another account by e-mail

Passwords are hashed with scrypt (Python's hashlib, no extra dependency) and a random salt.
A session is a random token in an HttpOnly cookie; only its SHA-256 is stored (the
login_sessions table), so logout really ends it and every api-service replica can check it
without a shared secret.

Access rules live in deps.py: demo families (no members) are readable by anyone; a private
family only by its members, who may also write to it in the public cloud demo.
"""

import hashlib
import hmac
import re
import secrets
from datetime import UTC, datetime, timedelta

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator

from deps import current_account, get_conn, require_family, session_cookie, token_hash
from reminisce_common import db
from reminisce_common.config import get_settings

router = APIRouter(tags=["accounts"])

SESSION_DAYS = 14
# Password guessing: after this many failed logins for one e-mail within the window, that e-mail
# gets 429 until the window has passed. Per e-mail, not per IP, so visitors behind one network
# (a showcase, the load balancer) never lock each other out.
MAX_FAILURES, FAILURE_WINDOW = 10, timedelta(minutes=15)
# scrypt cost: n=2**14, r=8, p=1 uses 16 MiB and ~50 ms per hash (OWASP's minimum for scrypt).
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 1
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def hash_password(password: str) -> str:
    """scrypt$n$r$p$salt$hash, with a fresh 16-byte salt."""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """True if password matches a hash_password() string (constant-time compare)."""
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    candidate = hashlib.scrypt(
        password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32
    )
    return hmac.compare_digest(candidate.hex(), digest)


# Checked against when the e-mail is unknown, so that case takes as long as a wrong password
# and response times do not reveal which e-mails have accounts.
DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


class Credentials(BaseModel):
    email: str = Field(..., max_length=254)
    password: str = Field(..., min_length=8, max_length=200)

    @field_validator("email")
    @classmethod
    def normalise_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not EMAIL.match(value):
            raise ValueError("not an e-mail address")
        return value


class Signup(Credentials):
    display_name: str = Field(..., min_length=1, max_length=100)


class NewFamily(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    focal_person: str = Field(
        ..., min_length=1, max_length=100, description="Whose memories this family collects"
    )


class NewMember(BaseModel):
    email: str = Field(..., max_length=254)


def start_session(conn: psycopg.Connection, account_id: str, response: Response) -> None:
    """Store a new session and set its cookie on the response; drop this account's expired ones."""
    db.execute_global(
        conn,
        "DELETE FROM login_sessions WHERE account_id = %(a)s AND expires_at <= now()",
        a=account_id,
    )
    token = secrets.token_urlsafe(32)
    expires = datetime.now(UTC) + timedelta(days=SESSION_DAYS)
    db.execute_global(
        conn,
        "INSERT INTO login_sessions (token_hash, account_id, expires_at) "
        "VALUES (%(h)s, %(a)s, %(e)s)",
        h=token_hash(token),
        a=account_id,
        e=expires,
    )
    response.set_cookie(
        session_cookie(),
        token,
        max_age=SESSION_DAYS * 86400,
        httponly=True,  # not readable from JavaScript
        samesite="lax",  # not sent on cross-site POSTs (CSRF)
        secure=get_settings().session_cookie_secure,  # HTTPS only in the cloud
        path="/",
    )


def account_view(conn: psycopg.Connection, account: dict) -> dict:
    """The account plus the families it belongs to (what /auth/me returns)."""
    families = db.fetch_all_global(
        conn,
        """SELECT f.id, f.name, m.role FROM family_members m
           JOIN families f ON f.id = m.family_id
           WHERE m.account_id = %(a)s ORDER BY f.name""",
        a=account["id"],
    )
    return {
        "id": str(account["id"]),
        "email": account["email"],
        "display_name": account["display_name"],
        "families": families,
    }


@router.post("/auth/signup", status_code=201)
def signup(
    body: Signup, response: Response, conn: psycopg.Connection = Depends(get_conn, scope="function")
):
    """Create an account (409 if the e-mail is taken) and log it in."""
    row = db.execute_global(
        conn,
        """INSERT INTO accounts (email, display_name, password_hash)
           VALUES (%(email)s, %(name)s, %(hash)s)
           ON CONFLICT (email) DO NOTHING
           RETURNING id, email, display_name""",
        email=body.email,
        name=body.display_name.strip(),
        hash=hash_password(body.password),
    )
    if row is None:
        raise HTTPException(status_code=409, detail="an account with this e-mail already exists")
    start_session(conn, row["id"], response)
    return account_view(conn, row)


@router.post("/auth/login")
def login(
    body: Credentials,
    response: Response,
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Log in; the same 401 for an unknown e-mail and a wrong password; 429 after too many."""
    since = datetime.now(UTC) - FAILURE_WINDOW
    recent = db.fetch_one_global(
        conn,
        "SELECT count(*) AS n FROM login_failures WHERE email = %(e)s AND failed_at > %(since)s",
        e=body.email,
        since=since,
    )
    if recent["n"] >= MAX_FAILURES:
        raise HTTPException(
            status_code=429, detail="too many failed attempts; try again in 15 minutes"
        )
    row = db.fetch_one_global(
        conn,
        "SELECT id, email, display_name, password_hash FROM accounts WHERE email = %(email)s",
        email=body.email,
    )
    stored = row["password_hash"] if row else DUMMY_HASH
    if not verify_password(body.password, stored) or row is None:
        db.execute_global(conn, "INSERT INTO login_failures (email) VALUES (%(e)s)", e=body.email)
        db.execute_global(  # keep the table small: older failures no longer count
            conn, "DELETE FROM login_failures WHERE failed_at <= %(since)s", since=since
        )
        conn.commit()  # kept even though the 401 below rolls the request back
        raise HTTPException(status_code=401, detail="wrong e-mail or password")
    db.execute_global(conn, "DELETE FROM login_failures WHERE email = %(e)s", e=body.email)
    start_session(conn, row["id"], response)
    return account_view(conn, row)


@router.post("/auth/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Delete this session and clear the cookie (fine to call when not logged in)."""
    token = request.cookies.get(session_cookie())
    if token:
        db.execute_global(
            conn, "DELETE FROM login_sessions WHERE token_hash = %(h)s", h=token_hash(token)
        )
    response.delete_cookie(session_cookie(), path="/", secure=get_settings().session_cookie_secure)


@router.get("/auth/me")
def me(
    account: dict | None = Depends(current_account),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """The logged-in account and its families; null when not logged in.

    200 null rather than 401: being signed out is a normal state the page checks on every load,
    not an error, so the browser does not log a failed request for it.
    """
    if account is None:
        return None
    return account_view(conn, account)


def new_family_id(name: str) -> str:
    """A readable, unguessable slug: fam-<name>-<6 random hex>."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30] or "family"
    return f"fam-{slug}-{secrets.token_hex(3)}"


@router.post("/families", status_code=201, tags=["families"])
def create_family(
    body: NewFamily,
    account: dict | None = Depends(current_account),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Create a private family with its focal person; the caller is its owner.

    External model APIs stay off (allow_external_models false), as for every new family.
    """
    if account is None:
        raise HTTPException(status_code=401, detail="log in to create a family")
    family_id = new_family_id(body.name)
    db.execute_global(
        conn,
        "INSERT INTO families (id, name, is_private) VALUES (%(id)s, %(name)s, true)",
        id=family_id,
        name=body.name.strip(),
    )
    db.execute(
        conn,
        """INSERT INTO people (family_id, canonical_name, relationship_to_focal, is_focal)
           VALUES (%(family_id)s, %(person)s, 'self', true)""",
        family_id=family_id,
        person=body.focal_person.strip(),
    )
    db.execute(
        conn,
        """INSERT INTO family_members (family_id, account_id, role)
           VALUES (%(family_id)s, %(account)s, 'owner')""",
        family_id=family_id,
        account=account["id"],
    )
    return {"id": family_id, "name": body.name.strip(), "role": "owner"}


@router.post("/families/{family_id}/members", status_code=202, tags=["families"])
def add_member(
    body: NewMember,
    family_id: str = Depends(require_family),
    account: dict | None = Depends(current_account),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """The family's owner adds an existing account (by e-mail) as a member.

    The answer is the same whether or not the e-mail has an account (202), so this cannot be
    used to find out who has signed up.
    """
    owner = account and db.fetch_one(
        conn,
        """SELECT 1 AS ok FROM family_members WHERE family_id = %(family_id)s
           AND account_id = %(account)s AND role = 'owner'""",
        family_id=family_id,
        account=account["id"],
    )
    if not owner:
        raise HTTPException(status_code=403, detail="only the family's owner can add members")
    other = db.fetch_one_global(
        conn, "SELECT id FROM accounts WHERE email = %(e)s", e=body.email.strip().lower()
    )
    if other is not None:
        db.execute(
            conn,
            """INSERT INTO family_members (family_id, account_id, role)
               VALUES (%(family_id)s, %(account)s, 'member') ON CONFLICT DO NOTHING""",
            family_id=family_id,
            account=other["id"],
        )
    return {"family_id": family_id, "email": body.email.strip().lower()}
