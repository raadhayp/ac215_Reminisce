"""Test helpers shared by every service's test suite.

- `apply_test_env()` fills in any setting the shell has not set: defaults from .env.example,
  with mock models, local storage and a `reminisce_test` database on the compose host port.
- `reset_test_database()` recreates the schema from db/init.sql in the test database.
  It refuses to touch any database whose name does not end in `_test`.
"""

import os
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from reminisce_common.config import Settings


def repo_root() -> Path:
    """Find the repository root (the folder containing db/init.sql)."""
    here = Path(__file__).resolve()
    for parent in [Path.cwd(), *Path.cwd().parents, *here.parents]:
        if (parent / "db" / "init.sql").exists():
            return parent
    raise FileNotFoundError("Could not locate db/init.sql above the current directory")


def env_example() -> dict[str, str]:
    """KEY=VALUE pairs from .env.example, the one place default settings are written down."""
    values = {}
    for line in (repo_root() / ".env.example").read_text().splitlines():
        key, sep, value = line.partition("=")
        if sep and not line.lstrip().startswith("#"):
            values[key.strip()] = value.strip()
    return values


def apply_test_env(tmp_dir: Path) -> None:
    """Set test values for unset variables; data paths point at the real repo data."""
    defaults = env_example()
    overrides = {
        "POSTGRES_DB": "reminisce_test",
        "POSTGRES_HOST": "localhost",
        "POSTGRES_PORT": defaults["POSTGRES_HOST_PORT"],
        "MOCK_MODELS": "true",
        "OPENAI_API_KEY": "",
        "STORAGE_BACKEND": "local",
        "PROCESSOR_URL": "",
        "GIT_COMMIT": "test",
        "SYNTHETIC_DIR": str(repo_root() / "data" / "synthetic"),
        "GENERATED_DIR": str(tmp_dir / "generated"),
        "REAL_DIR": str(tmp_dir / "real"),
        "REAL_DVC_FILE": str(tmp_dir / "real.dvc"),
        "CACHE_DIR": str(tmp_dir / "cache"),
        "UPLOAD_DIR": str(tmp_dir / "uploads"),
        "LOG_DIR": str(tmp_dir / "logs"),
    }
    for key, value in {**defaults, **overrides}.items():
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
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(settings.postgres_db)))
    schema = (repo_root() / "db" / "init.sql").read_text()
    with psycopg.connect(settings.conninfo(), autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        conn.execute(schema)
