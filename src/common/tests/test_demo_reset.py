"""scripts/demo_reset.sql (make demo-reset) deletes only seed families, test accounts and empty
Probe families, leaves pilot and private families byte-identical, and refuses anything ambiguous."""

import json

import psycopg
import pytest

from reminisce_common.testing import repo_root, require_database, reset_test_database

SEEDS = {"fam-okafor", "fam-russo", "fam-marsh"}
FIXTURE = """
INSERT INTO families (id, name) VALUES
    ('fam-okafor', 'The Okafor family'), ('fam-russo', 'The Russo family'),
    ('pilot-01', 'Pilot 01'), ('probe-1', 'Probe');
INSERT INTO families (id, name, is_private) VALUES ('fam-mine-abc123', 'Mine', true),
    ('fam-probe-private-1', 'Probe private', true);
INSERT INTO people (family_id, canonical_name, needs_confirmation) VALUES
    ('fam-russo', 'E2E Tester', true), ('pilot-01', 'Pia', false), ('fam-mine-abc123', 'Me', false);
INSERT INTO media_items (family_id, kind, uri, sha256, family_notes, source, status) VALUES
    ('fam-russo', 'photo', 'file:///data/uploads/a.png', 'a', '{"caption": "Test picnic"}',
     'upload', 'done'),
    ('fam-okafor', 'photo', 'file:///data/synthetic/b.jpg', 'b', '{}', 'synthetic', 'done'),
    ('pilot-01', 'photo', 'file:///data/raw/real/c.jpg', 'c', '{}', 'real', 'done');
INSERT INTO memory_events (family_id, title, summary) VALUES ('pilot-01', 'Beach', 'A beach day.');
INSERT INTO chat_messages (family_id, conversation_id, role, content) VALUES
    ('fam-okafor', gen_random_uuid(), 'user', 'agent question'),
    ('pilot-01', gen_random_uuid(), 'user', 'real question');
INSERT INTO accounts (email, display_name, password_hash) VALUES
    ('secprobe-1@reminisce.test', 'Probe', 'x'), ('ana@example.org', 'Ana', 'x'),
    ('teammate@college.harvard.edu', 'Teammate', 'x');
INSERT INTO family_members SELECT 'probe-1', id, 'owner' FROM accounts
    WHERE email LIKE 'secprobe-%';
INSERT INTO family_members SELECT 'fam-probe-private-1', id, 'owner' FROM accounts
    WHERE email LIKE 'secprobe-%';
INSERT INTO family_members SELECT 'fam-mine-abc123', id, 'owner' FROM accounts
    WHERE email = 'teammate@college.harvard.edu';
INSERT INTO family_members SELECT 'fam-mine-abc123', id, 'member' FROM accounts
    WHERE email = 'ana@example.org';
INSERT INTO login_failures (email) VALUES
    ('secprobe-2@reminisce.test'), ('teammate@college.harvard.edu');
"""
KEPT = ("pilot-01", "fam-mine-abc123", "fam-probe-private-1")


def run_reset(conn, families: str = "", confirm: bool = True) -> None:
    """What `make demo-reset` sends to psql, minus the re-ingest."""
    script = (repo_root() / "scripts" / "demo_reset.sql").read_text()
    end = "COMMIT;" if confirm else "ROLLBACK;"
    conn.execute(f"BEGIN; SET LOCAL demo_reset.families = '{families}';\n{script}\n{end}")


def snapshot(conn) -> str:
    """Every row of the tables the fixture touches, as text, for an exact comparison."""
    tables = ["families", "people", "media_items", "memory_events", "chat_messages",
              "accounts", "family_members", "login_failures"]  # fmt: skip
    return json.dumps(
        {t: conn.execute(f"SELECT x::text FROM {t} x ORDER BY 1").fetchall() for t in tables}
    )


def kept_snapshot(conn) -> str:
    """Rows of the families that must never change."""
    out = {}
    for t in ["families", "people", "media_items", "memory_events", "chat_messages"]:
        col = "id" if t == "families" else "family_id"
        out[t] = conn.execute(
            f"SELECT x::text FROM {t} x WHERE {col} = ANY(%s) ORDER BY 1", (list(KEPT),)
        ).fetchall()
    return json.dumps(out)


@pytest.fixture
def conn(settings):
    require_database(settings)
    reset_test_database(settings)
    with psycopg.connect(settings.conninfo(), autocommit=True) as c:
        c.execute(FIXTURE)
        yield c


def ids(conn, sql: str) -> set[str]:
    return {r[0] for r in conn.execute(sql).fetchall()}


def test_seed_list_matches_the_seed_data():
    on_disk = {
        json.loads(p.read_text())["family_id"]
        for p in (repo_root() / "data" / "synthetic" / "families").glob("*/family.json")
    }
    assert on_disk == SEEDS
    script = (repo_root() / "scripts" / "demo_reset.sql").read_text()
    assert "'fam-okafor,fam-russo,fam-marsh'" in script


@pytest.mark.integration
def test_apply_deletes_only_test_data(conn):
    before = kept_snapshot(conn)
    run_reset(conn)
    assert ids(conn, "SELECT id FROM families") == set(KEPT)
    assert ids(conn, "SELECT email FROM accounts") == {"teammate@college.harvard.edu"}
    assert ids(conn, "SELECT email FROM login_failures") == {"teammate@college.harvard.edu"}
    assert kept_snapshot(conn) == before
    # the test account's membership in a real private family goes, the owner's stays
    assert conn.execute(
        "SELECT count(*) FROM family_members WHERE family_id = 'fam-mine-abc123'"
    ).fetchone() == (1,)


@pytest.mark.integration
def test_family_option_limits_the_seed_families(conn):
    run_reset(conn, "fam-okafor")
    assert ids(conn, "SELECT id FROM families") == {*KEPT, "fam-russo"}


@pytest.mark.integration
def test_dry_run_changes_nothing(conn):
    before = snapshot(conn)
    run_reset(conn, confirm=False)
    assert snapshot(conn) == before


@pytest.mark.integration
@pytest.mark.parametrize(
    ("setup", "families", "message"),
    [
        ("", "pilot-01", "not a seed family"),
        (
            "INSERT INTO media_items (family_id, kind, uri, sha256, source) "
            "VALUES ('fam-russo', 'photo', 'u', 'r', 'real')",
            "",
            "real media",
        ),
        (
            "INSERT INTO memory_events (family_id, title, summary) VALUES ('probe-1', 't', 's')",
            "",
            "probe-named family",
        ),
        (
            "INSERT INTO family_members SELECT 'probe-1', id, 'member' FROM accounts "
            "WHERE email = 'teammate@college.harvard.edu'",
            "",
            "probe-named family",
        ),
        (
            "INSERT INTO media_items (family_id, kind, uri, sha256, source) "
            "VALUES ('pilot-01', 'photo', 'u', 'p', 'real')",
            "",
            "pending",
        ),
    ],
)
def test_refuses_when_the_target_is_not_clear(conn, setup, families, message):
    if setup:
        conn.execute(setup)
    before = snapshot(conn)
    with pytest.raises(psycopg.errors.RaiseException, match=message):
        run_reset(conn, families)
    conn.execute("ROLLBACK")
    assert snapshot(conn) == before
