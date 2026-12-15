"""Accounts, login sessions and private families (auth.py, deps.py), against the test Postgres.

The seeded families fam-a and fam-b have no members, so they are demo families: readable by
anyone. A family created through POST /families is private to its members.
"""

import pytest
from conftest import photo_bytes
from fastapi.testclient import TestClient

from reminisce_common import db
from reminisce_common.config import get_settings

PASSWORD = "correct horse battery"


def signup(client, email="ann@example.com", name="Ann"):
    return client.post(
        "/auth/signup", json={"email": email, "password": PASSWORD, "display_name": name}
    )


@pytest.fixture
def other(client):
    """A second browser (its own cookie jar) on the same app."""
    import main

    with TestClient(main.app) as c:
        yield c


@pytest.fixture
def demo(monkeypatch):
    """PUBLIC_DEMO=true for one test, as on the cloud deployment."""
    monkeypatch.setenv("PUBLIC_DEMO", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def make_family(client, name="Our Family", focal="Grandma Rosa"):
    r = client.post("/families", json={"name": name, "focal_person": focal})
    assert r.status_code == 201
    return r.json()["id"]


# --- passwords and sessions ------------------------------------------------------------------


def test_password_hash_round_trip_and_salt():
    """A hash verifies only its own password, and two hashes of one password differ (salt)."""
    import auth

    h = auth.hash_password("secret-123")
    assert h.startswith("scrypt$") and "secret-123" not in h
    assert auth.verify_password("secret-123", h)
    assert not auth.verify_password("secret-124", h)
    assert auth.hash_password("secret-123") != h
    assert not auth.verify_password("x", "not-a-hash")
    assert not auth.verify_password("x", "bcrypt$1$2$3$aa$bb")


def test_signup_logs_in_and_me_returns_the_account(client):
    """Signup sets an HttpOnly session cookie; /auth/me then knows who this is."""
    r = signup(client, email="  Ann@Example.com ")
    assert r.status_code == 201
    assert r.json()["email"] == "ann@example.com"  # normalised
    cookie = r.headers["set-cookie"]
    assert cookie.startswith("reminisce_session=")  # plain name over http (local)
    assert "reminisce_session=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    me = client.get("/auth/me").json()
    assert me["display_name"] == "Ann" and me["families"] == []


def test_only_the_token_hash_is_stored(client, settings):
    """The sessions table never holds the cookie's token itself, nor accounts the password."""
    signup(client)
    token = client.cookies["reminisce_session"]
    with db.connect(settings) as conn:
        stored = db.fetch_all_global(conn, "SELECT token_hash FROM login_sessions")
        account = db.fetch_one_global(conn, "SELECT password_hash FROM accounts")
    assert [r["token_hash"] for r in stored] != [token] and len(stored) == 1
    assert PASSWORD not in account["password_hash"]


def test_duplicate_email_and_weak_input_are_rejected(client):
    """409 for an e-mail already in use; 422 for a short password or a non-address."""
    assert signup(client).status_code == 201
    assert signup(client, email="ANN@example.com").status_code == 409
    short = {"email": "b@example.com", "password": "short", "display_name": "B"}
    assert client.post("/auth/signup", json=short).status_code == 422
    bad = {"email": "not-an-email", "password": PASSWORD, "display_name": "B"}
    assert client.post("/auth/signup", json=bad).status_code == 422


def test_login_logout_and_wrong_password(client, other):
    """Login works from another browser; a wrong password or unknown e-mail is the same 401."""
    signup(client)
    wrong = other.post("/auth/login", json={"email": "ann@example.com", "password": "nope-nope"})
    unknown = other.post("/auth/login", json={"email": "zed@example.com", "password": PASSWORD})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert (
        other.post("/auth/login", json={"email": "ann@example.com", "password": PASSWORD})
    ).status_code == 200
    assert other.get("/auth/me").status_code == 200
    assert other.post("/auth/logout").status_code == 204
    assert other.get("/auth/me").status_code == 401
    assert client.get("/auth/me").status_code == 200  # the first browser's session survives


def test_logout_ends_the_session_server_side(client, other):
    """A stolen cookie stops working after logout, because the row is deleted."""
    signup(client)
    token = client.cookies["reminisce_session"]
    client.post("/auth/logout")
    other.cookies.set("reminisce_session", token)
    assert other.get("/auth/me").status_code == 401


def test_expired_session_is_ignored(client, settings):
    """A session past expires_at no longer identifies anyone."""
    signup(client)
    with db.connect(settings) as conn:
        db.execute_global(conn, "UPDATE login_sessions SET expires_at = now() - interval '1 s'")
    assert client.get("/auth/me").status_code == 401


def test_garbage_cookie_is_just_anonymous(client):
    """An unknown token is treated as not logged in, not as an error."""
    client.cookies.set("reminisce_session", "made-up")
    assert client.get("/auth/me").status_code == 401
    assert client.get("/families").status_code == 200


# --- private families ------------------------------------------------------------------------


def test_create_family_needs_login(client):
    """Anonymous visitors cannot create families."""
    r = client.post("/families", json={"name": "X", "focal_person": "Y"})
    assert r.status_code == 401


def test_new_family_is_private_with_its_focal_person(client, other):
    """The creator owns it and sees it first; a stranger and an anonymous visitor get 404."""
    signup(client)
    fam = make_family(client)
    assert fam.startswith("fam-our-family-")
    listed = client.get("/families").json()
    assert listed[0]["id"] == fam and listed[0]["mine"] is True
    assert {f["id"] for f in listed} >= {"fam-a", "fam-b"}  # demo families still listed
    people = client.get(f"/families/{fam}/people").json()
    assert [(p["canonical_name"], p["is_focal"]) for p in people] == [("Grandma Rosa", True)]
    assert client.get("/auth/me").json()["families"][0]["role"] == "owner"

    assert other.get(f"/families/{fam}/people").status_code == 404  # anonymous
    assert fam not in {f["id"] for f in other.get("/families").json()}
    signup(other, email="eve@example.com", name="Eve")
    assert other.get(f"/families/{fam}/memories").status_code == 404  # another account
    assert fam not in {f["id"] for f in other.get("/families").json()}


def test_retrieve_applies_the_same_access_rule(client, other):
    """POST /retrieve (family id in the body) cannot read a private family either."""
    signup(client)
    fam = make_family(client)
    body = {"family_id": fam, "query": "beach", "k": 3}
    assert client.post("/retrieve", json=body).status_code == 200
    assert other.post("/retrieve", json=body).status_code == 404
    assert other.post("/retrieve", json={**body, "family_id": "fam-a"}).status_code == 200


def test_owner_adds_a_member_who_then_sees_the_family(client, other):
    """Only the owner may add members, only existing accounts, and the member gets access."""
    signup(client)
    fam = make_family(client)
    signup(other, email="bob@example.com", name="Bob")
    url = f"/families/{fam}/members"
    assert other.post(url, json={"email": "ann@example.com"}).status_code == 404  # not visible
    # The same answer with or without an account behind the e-mail (no account probing).
    nobody = client.post(url, json={"email": "nobody@example.com"})
    bob = client.post(url, json={"email": "Bob@Example.com"})
    assert nobody.status_code == bob.status_code == 202
    assert nobody.json().keys() == bob.json().keys()
    assert client.post(url, json={"email": "bob@example.com"}).status_code == 202  # idempotent
    assert other.get(f"/families/{fam}/people").status_code == 200
    assert other.post(url, json={"email": "ann@example.com"}).status_code == 403  # not owner
    demo_family = client.post("/families/fam-a/members", json={"email": "bob@example.com"})
    assert demo_family.status_code == 403  # a demo family has no owner


# --- the public demo ---------------------------------------------------------------------------


def test_public_demo_lets_members_write_to_their_own_family(client, other, demo, monkeypatch):
    """In the cloud demo a member can write to a private family; demo families stay read-only.

    Uploads are refused there even for members unless PUBLIC_DEMO_UPLOADS=true.
    """
    files = {"photo": ("a.jpg", photo_bytes(), "image/jpeg")}
    form = {"notes": "At the lake", "uploader_name": "Ann", "consent_store": "true"}
    plan = {"scheduled_for": "2027-01-05T10:00:00Z", "kind": "adaptive"}
    signup(client)
    fam = make_family(client)
    assert client.post(f"/families/{fam}/uploads", data=form, files=files).status_code == 403
    monkeypatch.setenv("PUBLIC_DEMO_UPLOADS", "true")
    get_settings.cache_clear()
    r = client.post(f"/families/{fam}/uploads", data=form, files=files)
    assert r.status_code == 202, r.text
    assert client.post("/families/fam-a/uploads", data=form, files=files).status_code == 403
    signup(other, email="eve@example.com", name="Eve")
    assert other.post(f"/families/{fam}/uploads", data=form, files=files).status_code == 404
    assert other.post(f"/families/{fam}/schedule", json=plan).status_code == 404


def test_every_family_route_checks_access(client):
    """Every /families/{family_id}/... route runs require_family (directly or nested)."""
    from test_deps import _api_routes

    import main
    from deps import require_family

    def uses(dependant):
        return any(d.call is require_family or uses(d) for d in dependant.dependencies)

    unchecked = [
        r.path
        for r in _api_routes(main.app.routes)
        if "{family_id}" in r.path and not uses(r.dependant)
    ]
    assert unchecked == []


def test_secure_cookie_uses_the_host_prefix(client, monkeypatch):
    """Over HTTPS the cookie is __Host-…, Secure: another *.sslip.io site cannot plant one."""
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "true")
    get_settings.cache_clear()
    try:
        cookie = signup(client).headers["set-cookie"]
        assert cookie.startswith("__Host-reminisce_session=")
        assert "Secure" in cookie and "Path=/" in cookie and "Domain" not in cookie
    finally:
        get_settings.cache_clear()


def test_a_private_memory_never_reaches_a_non_member(client, other, settings):
    """Data integrity (d): a private family's memory text, chunk and photo are served only to
    its members, through search, Ask, memories and media, and never in another family's search."""
    from conftest import _event

    signup(client)
    fam = make_family(client)
    with db.connect(settings) as conn:
        event, media = _event(conn, fam, "Private picnic", "Secret Cove", "1999", [], [])
    ask = {"message": "Tell me about the picnic at Secret Cove"}
    search = {"family_id": fam, "query": "picnic at Secret Cove", "k": 5}
    urls = [
        f"/families/{fam}/memories",
        f"/families/{fam}/memories/{event}",
        f"/families/{fam}/media/{media}",
        f"/families/{fam}/review",
    ]

    hits = client.post("/retrieve", json=search).json()["results"]
    assert [h["event_id"] for h in hits] == [event]  # the member sees it
    assert (
        client.post(f"/families/{fam}/chat", json=ask).json()["citations"][0]["event_id"] == event
    )
    assert all(client.get(u).status_code == 200 for u in urls)

    signup(other, email="eve@example.com", name="Eve")
    assert other.post("/retrieve", json=search).status_code == 404
    assert other.post(f"/families/{fam}/chat", json=ask).status_code == 404
    assert [other.get(u).status_code for u in urls] == [404] * len(urls)
    for demo in ("fam-a", "fam-b"):  # family_id filters search and Ask, so nothing crosses over
        found = other.post("/retrieve", json={**search, "family_id": demo}).json()["results"]
        assert event not in {h["event_id"] for h in found}
        cited = other.post(f"/families/{demo}/chat", json=ask).json()["citations"]
        assert event not in {c["event_id"] for c in cited}


def test_a_family_stays_private_without_members(client, other, settings):
    """Privacy is a column: deleting the owner's account does not make the family public."""
    signup(client)
    fam = make_family(client)
    with db.connect(settings) as conn:
        db.execute_global(conn, "DELETE FROM accounts WHERE email = 'ann@example.com'")
    assert other.get(f"/families/{fam}/people").status_code == 404
    assert fam not in {f["id"] for f in other.get("/families").json()}


def test_expired_sessions_are_purged_at_login(client, settings):
    """Logging in removes the account's expired sessions, so the table does not grow forever."""
    signup(client)
    with db.connect(settings) as conn:
        db.execute_global(conn, "UPDATE login_sessions SET expires_at = now() - interval '1 s'")
    client.post("/auth/login", json={"email": "ann@example.com", "password": PASSWORD})
    with db.connect(settings) as conn:
        rows = db.fetch_all_global(conn, "SELECT expires_at > now() AS live FROM login_sessions")
    assert [r["live"] for r in rows] == [True]


def test_cross_site_writes_are_refused(client):
    """A POST whose Origin is another host is refused; same host or no Origin is fine."""
    body = {"email": "ann@example.com", "password": PASSWORD, "display_name": "Ann"}
    evil = client.post("/auth/signup", json=body, headers={"Origin": "http://1-2-3-4.sslip.io"})
    assert evil.status_code == 403
    same = client.post(
        "/auth/signup",
        json=body,
        headers={"Origin": "https://app.example", "X-Forwarded-Host": "app.example"},
    )
    assert same.status_code == 201
    assert client.get("/families", headers={"Origin": "http://elsewhere"}).status_code == 200


def test_public_demo_keeps_only_known_stop_reasons(client, demo):
    """Strangers cannot store free text through a session's stop reason on the demo."""
    session = client.post("/families/fam-a/sessions", json={"kind": "baseline"}).json()
    url = f"/families/fam-a/sessions/{session['id']}/end"
    ended = client.post(url, json={"stop_reason": "visit evil.example"}).json()
    assert ended["stop_reason"] == "other"


def test_repeated_wrong_passwords_are_throttled_per_email(client, other):
    """After 10 failures in 15 minutes the e-mail gets 429; other e-mails are unaffected."""
    import auth

    signup(client)
    wrong = {"email": "ann@example.com", "password": "wrong-password"}
    for _ in range(auth.MAX_FAILURES):
        assert other.post("/auth/login", json=wrong).status_code == 401
    assert other.post("/auth/login", json=wrong).status_code == 429
    right = {"email": "ann@example.com", "password": PASSWORD}
    assert other.post("/auth/login", json=right).status_code == 429  # even the right one
    signup(other, email="bob@example.com", name="Bob")
    bob = {"email": "bob@example.com", "password": PASSWORD}
    assert other.post("/auth/login", json=bob).status_code == 200


def test_a_successful_login_clears_the_failures(client, other, settings):
    """Failures below the limit are forgotten after a successful login."""
    signup(client)
    wrong = {"email": "ann@example.com", "password": "wrong-password"}
    for _ in range(3):
        other.post("/auth/login", json=wrong)
    right = {"email": "ann@example.com", "password": PASSWORD}
    assert other.post("/auth/login", json=right).status_code == 200
    with db.connect(settings) as conn:
        left = db.fetch_one_global(conn, "SELECT count(*) AS n FROM login_failures")
    assert left["n"] == 0
