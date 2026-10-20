"""Test helpers shared by every service's test suite.

- `apply_test_env()` fills in safe defaults for any setting the shell has not set
  (mock models, local storage, a `reminisce_test` database on the compose Postgres port).
- `reset_test_database()` recreates the schema from db/init.sql in the test database.
  It refuses to touch any database whose name does not end in `_test`.
"""

import os
from pathlib import Path

import psycopg
import pytest

from reminisce_common.config import Settings

TEST_DEFAULTS = {
    "POSTGRES_USER": "reminisce",
    "POSTGRES_PASSWORD": "reminisce_local_dev",
    "POSTGRES_DB": "reminisce_test",
    "POSTGRES_HOST": "localhost",
    "POSTGRES_PORT": "5433",
    "MOCK_MODELS": "true",
    "OPENAI_API_KEY": "",
    "TRANSCRIBE_MODEL": "whisper-1",
    "VLM_MODEL": "gpt-5-mini-2025-08-07",
    "EXTRACTION_MODEL": "gpt-5-mini-2025-08-07",
    "EMBEDDING_MODEL": "BAAI/bge-small-en-v1.5",
    "EVENT_MATCH_THRESHOLD": "0.94",
    "CHUNK_STRATEGY_VERSION": "event-v1",
    "BASELINE_SEED": "42",
    "STORAGE_BACKEND": "local",
    "GIT_COMMIT": "test",
}


def repo_root() -> Path:
    """Find the repository root (the folder containing db/init.sql)."""
    here = Path(__file__).resolve()
    for parent in [Path.cwd(), *Path.cwd().parents, *here.parents]:
        if (parent / "db" / "init.sql").exists():
            return parent
    raise FileNotFoundError("Could not locate db/init.sql above the current directory")


def apply_test_env(tmp_dir: Path) -> None:
    """Set test defaults for unset variables; data paths point at the real repo data."""
    root = repo_root()
    paths = {
        "SYNTHETIC_DIR": str(root / "data" / "synthetic"),
        "REAL_DIR": str(tmp_dir / "real"),
        "REAL_DVC_FILE": str(tmp_dir / "real.dvc"),
        "CACHE_DIR": str(tmp_dir / "cache"),
        "UPLOAD_DIR": str(tmp_dir / "uploads"),
        "LOG_DIR": str(tmp_dir / "logs"),
    }
    for key, value in {**TEST_DEFAULTS, **paths}.items():
        if not os.environ.get(key):
            os.environ[key] = value


def database_available(settings: Settings) -> bool:
    """True if the Postgres server in the settings accepts connections."""
    try:
        admin = settings.conninfo().replace(f"dbname={settings.postgres_db}", "dbname=postgres")
        with psycopg.connect(admin, connect_timeout=2):
            return True
    except psycopg.OperationalError:
        return False


def require_database(settings: Settings) -> None:
    """Skip a test when Postgres is unreachable, or fail it when REQUIRE_DB=1.

    `make test` and CI set REQUIRE_DB=1, so a missing database can never turn the
    integration tests into silent skips there.
    """
    if database_available(settings):
        return
    message = (
        f"Postgres not reachable at {settings.postgres_host}:{settings.postgres_port} "
        "(run `docker compose up -d postgres`)"
    )
    if os.environ.get("REQUIRE_DB") == "1":
        pytest.fail(message)
    pytest.skip(message)


def reset_test_database(settings: Settings) -> None:
    """Create the test database if needed and rebuild its schema from db/init.sql."""
    if not settings.postgres_db.endswith("_test"):
        raise RuntimeError(f"Refusing to reset non-test database {settings.postgres_db!r}")
    admin = settings.conninfo().replace(f"dbname={settings.postgres_db}", "dbname=postgres")
    with psycopg.connect(admin, autocommit=True) as conn:
        exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (settings.postgres_db,)
        ).fetchone()
        if not exists:
            conn.execute(f'CREATE DATABASE "{settings.postgres_db}"')
    schema = (repo_root() / "db" / "init.sql").read_text()
    with psycopg.connect(settings.conninfo(), autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        conn.execute(schema)
