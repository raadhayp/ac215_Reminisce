"""API fixtures: test env, a seeded two-family database, and a TestClient."""

import tempfile
from pathlib import Path

import pytest

from reminisce_common.testing import apply_test_env


def pytest_configure(config):
    """Apply test defaults before any module reads settings."""
    apply_test_env(Path(tempfile.mkdtemp(prefix="reminisce-api-")))


@pytest.fixture
def settings():
    from reminisce_common.config import get_settings

    get_settings.cache_clear()
    return get_settings()


def _event(conn, family_id, title, place, date, people, facts):
    """Insert one fully processed event (event, people, photo, facts, chunk)."""
    from pgvector import Vector

    from reminisce_common import db
    from reminisce_common.chunks import CHUNK_STRATEGY_VERSION
    from reminisce_common.embeddings import embed

    event = db.execute(
        conn,
        """INSERT INTO memory_events (family_id, title, summary, approx_date, place, life_period)
           VALUES (%(family_id)s, %(t)s, %(s)s, %(d)s, %(p)s, 'midlife') RETURNING id""",
        family_id=family_id,
        t=title,
        s=f"{title} at {place}.",
        d=date,
        p=place,
    )
    from reminisce_common.config import get_settings

    photo = get_settings().upload_dir / family_id / f"{title[:5]}.jpg"  # media must live here
    photo.parent.mkdir(parents=True, exist_ok=True)
    photo.write_bytes(b"\xff\xd8 fake jpeg " + title.encode())
    media = db.execute(
        conn,
        """INSERT INTO media_items (family_id, kind, uri, sha256, family_notes, source, status)
           VALUES (%(family_id)s, 'photo', %(uri)s, %(sha)s, '{}', 'synthetic', 'done')
           RETURNING id""",
        family_id=family_id,
        uri=photo.as_uri(),
        sha=title,
    )
    db.execute(
        conn,
        """INSERT INTO event_media (event_id, media_item_id)
                        SELECT id, %(m)s FROM memory_events
                        WHERE id = %(e)s AND family_id = %(family_id)s""",
        family_id=family_id,
        e=event["id"],
        m=media["id"],
    )
    for pid in people:
        db.execute(
            conn,
            """INSERT INTO event_people (event_id, person_id)
                            SELECT id, %(p)s FROM memory_events
                            WHERE id = %(e)s AND family_id = %(family_id)s""",
            family_id=family_id,
            e=event["id"],
            p=pid,
        )
    for field, value, verified, source, group in facts:
        db.execute(
            conn,
            """INSERT INTO facts (family_id, event_id, field, value, source, verified,
                                  conflict_group)
               VALUES (%(family_id)s, %(e)s, %(f)s, %(v)s, %(src)s, %(ver)s, %(g)s)""",
            family_id=family_id,
            e=event["id"],
            f=field,
            v=value,
            src=source,
            ver=verified,
            g=group,
        )
    text = f"Title: {title}\nPlace: {place}"
    [vec] = embed([text])
    db.execute(
        conn,
        """INSERT INTO memory_chunks (event_id, family_id, chunk_text, embedding, embedding_model,
                                      chunk_strategy_version)
           VALUES (%(e)s, %(family_id)s, %(t)s, %(v)s, 'test-model', %(version)s)""",
        family_id=family_id,
        version=CHUNK_STRATEGY_VERSION,
        e=event["id"],
        t=text,
        v=Vector(vec),
    )
    return str(event["id"]), str(media["id"])


@pytest.fixture
def seeded(settings):
    """Two families. Both have a beach memory, so search must keep them apart."""
    from reminisce_common import db
    from reminisce_common.testing import require_database, reset_test_database

    require_database(settings)
    reset_test_database(settings)
    ids = {}
    with db.connect(settings) as conn:
        db.execute_global(
            conn,
            """INSERT INTO pipeline_runs (data_version, git_commit, models)
                                   VALUES ('syn-abc12345+gen-none+real-none', 'abc1234',
                                           '{"embedding": "test"}')""",
        )
        for fam, focal, other in [("fam-a", "Ann Focal", "Bob A"), ("fam-b", "Cat Focal", "Dan B")]:
            db.execute_global(
                conn, "INSERT INTO families (id, name) VALUES (%(id)s, %(id)s)", id=fam
            )
            f = db.execute(
                conn,
                """INSERT INTO people (family_id, canonical_name, is_focal)
                                    VALUES (%(family_id)s, %(n)s, true) RETURNING id""",
                family_id=fam,
                n=focal,
            )
            o = db.execute(
                conn,
                """INSERT INTO people (family_id, canonical_name, aliases)
                                    VALUES (%(family_id)s, %(n)s, '{Bobby}') RETURNING id""",
                family_id=fam,
                n=other,
            )
            beach = _event(
                conn,
                fam,
                f"{fam} beach day",
                "Sandy Beach",
                "1980-07",
                [f["id"], o["id"]],
                [
                    ("date", "1980-07", True, "family_upload", None),
                    ("place", "Sandy Beach", True, "family_upload", None),
                    ("person", other, True, "family_upload", None),
                    ("person", focal, True, "family_upload", None),
                    ("detail", "built a sandcastle", True, "family_upload", None),
                    ("detail", "SECRET GUESS", False, "llm_inferred", None),
                ],
            )
            group = "00000000-0000-0000-0000-00000000000" + ("a" if fam == "fam-a" else "b")
            party = _event(
                conn,
                fam,
                f"{fam} birthday party",
                "Town Hall",
                "1990",
                [f["id"]],
                [
                    ("date", "1990", True, "family_upload", group),
                    ("date", "1991", True, "family_upload", group),
                    ("place", "Town Hall", True, "family_upload", None),
                ],
            )
            ids[fam] = {"beach": beach, "party": party}
    return ids


@pytest.fixture
def client(seeded):
    from fastapi.testclient import TestClient

    import main

    with TestClient(main.app) as c:
        yield c


def photo_bytes(color: str = "white", fmt: str = "JPEG", size=(64, 48)) -> bytes:
    """A real, tiny image file (uploads must decode as JPEG, PNG or WebP)."""
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, fmt)
    return out.getvalue()
