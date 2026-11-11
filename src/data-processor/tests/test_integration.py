"""Integration tests against a real Postgres: uploads become events in the graph.

Families, people and media items are inserted directly (as the collector or API would),
then the processor runs on them with mock models.
"""

import json

import pytest

from reminisce_common import db
from reminisce_common.storage import path_to_uri, sha256_bytes

pytestmark = pytest.mark.integration


def load_family(settings, family_id):
    path = settings.synthetic_dir / "families" / family_id / "family.json"
    return json.loads(path.read_text()), path.parent


def seed_family(conn, family, base):
    """Insert the family and its people; return {name: id}."""
    db.execute_global(
        conn,
        "INSERT INTO families (id, name) VALUES (%(id)s, %(n)s)",
        id=family["family_id"],
        n=family["family_name"],
    )
    ids = {}
    for p in family["people"]:
        row = db.execute(
            conn,
            """INSERT INTO people (family_id, canonical_name, aliases, relationship_to_focal,
                                   birth_year, is_focal)
               VALUES (%(family_id)s, %(n)s, %(a)s, %(r)s, %(b)s, %(f)s) RETURNING id""",
            family_id=family["family_id"],
            n=p["name"],
            a=p.get("aliases", []),
            r=p["relationship"],
            b=p["birth_year"],
            f=p.get("is_focal", False),
        )
        ids[p["name"]] = str(row["id"])
    return ids


def register(conn, family, base, upload, with_audio=True, source="synthetic"):
    """Register one upload (photo + optional voice note) as pending; return the photo id."""
    notes = {
        k: upload[k]
        for k in (
            "notes",
            "caption",
            "approx_date",
            "place",
            "people_mentioned",
            "emotional_weight",
        )
    }
    notes["uploader_name"] = upload["uploader"]
    photo = base / upload["photo"]["file"]
    row = db.execute(
        conn,
        """INSERT INTO media_items (family_id, kind, uri, sha256, family_notes, source)
           VALUES (%(family_id)s, 'photo', %(uri)s, %(sha)s, %(notes)s, %(src)s) RETURNING id""",
        family_id=family["family_id"],
        uri=path_to_uri(photo),
        sha=sha256_bytes(photo.read_bytes()),
        notes=json.dumps(notes),
        src=source,
    )
    photo_id = str(row["id"])
    if with_audio and upload.get("voice_note"):
        audio = base / upload["voice_note"]["file"]
        db.execute(
            conn,
            """INSERT INTO media_items (family_id, kind, uri, sha256, family_notes, source,
                                        parent_media_id)
               VALUES (%(family_id)s, 'audio', %(uri)s, %(sha)s, %(notes)s, %(src)s, %(p)s)""",
            family_id=family["family_id"],
            uri=path_to_uri(audio),
            sha=sha256_bytes(audio.read_bytes()),
            notes=json.dumps(notes),
            src=source,
            p=photo_id,
        )
    return photo_id


def memory(family, key):
    return next(m for m in family["memories"] if m["memory_key"] == key)


@pytest.fixture
def pool(test_db):
    pool = db.make_pool(test_db, max_size=2)
    yield pool
    pool.close()


@pytest.fixture
def logger(test_db, tmp_path):
    from reminisce_common.logging import setup_logging

    return setup_logging("data-processor-test", tmp_path)


def test_upload_becomes_event_with_transcript_and_chunk(test_db, pool, logger):
    import orchestrator

    family, base = load_family(test_db, "fam-russo")
    with pool.connection() as conn:
        seed_family(conn, family, base)
        item = register(conn, family, base, memory(family, "r02")["uploads"][0])
    assert orchestrator.process_item(pool, item, logger) == "done"
    with pool.connection() as conn:
        events = db.fetch_all(
            conn,
            "SELECT * FROM memory_events WHERE family_id = %(family_id)s",
            family_id="fam-russo",
        )
        facts = db.fetch_all(
            conn, "SELECT * FROM facts WHERE family_id = %(family_id)s", family_id="fam-russo"
        )
        chunk = db.fetch_one(
            conn,
            "SELECT * FROM memory_chunks WHERE family_id = %(family_id)s",
            family_id="fam-russo",
        )
        transcript = db.fetch_one(
            conn,
            """SELECT t.* FROM transcripts t JOIN media_items m ON m.id = t.media_item_id
                     WHERE m.family_id = %(family_id)s""",
            family_id="fam-russo",
        )
        statuses = db.fetch_all(
            conn,
            "SELECT status FROM media_items WHERE family_id = %(family_id)s",
            family_id="fam-russo",
        )
    assert len(events) == 1
    assert events[0]["approx_date"] == "1967-07" and events[0]["life_period"] == "young_adult"
    assert any(f["field"] == "date" and f["verified"] for f in facts)
    assert all(f["source"] == "family_upload" for f in facts if f["verified"])
    assert transcript["pause_count"] > 0 and transcript["speech_rate_wpm"] > 0
    assert chunk["chunk_text"].startswith("Title:") and len(chunk["embedding"].to_list()) == 384
    assert {s["status"] for s in statuses} == {"done"}


def test_conflicting_year_links_and_flags(test_db, pool, logger):
    import orchestrator

    family, base = load_family(test_db, "fam-okafor")
    first, second = memory(family, "o05")["uploads"]
    with pool.connection() as conn:
        seed_family(conn, family, base)
        a = register(conn, family, base, first)
        b = register(conn, family, base, second)
    assert orchestrator.process_item(pool, a, logger) == "done"
    assert orchestrator.process_item(pool, b, logger) == "done"
    with pool.connection() as conn:
        events = db.fetch_all(
            conn,
            "SELECT id FROM memory_events WHERE family_id = %(family_id)s",
            family_id="fam-okafor",
        )
        dates = db.fetch_all(
            conn,
            """SELECT value, conflict_group FROM facts
                     WHERE family_id = %(family_id)s AND field = 'date' ORDER BY value""",
            family_id="fam-okafor",
        )
        media = db.fetch_all(
            conn,
            """SELECT count(*) AS n FROM event_media em
                                      JOIN memory_events e ON e.id = em.event_id
                                      WHERE e.family_id = %(family_id)s""",
            family_id="fam-okafor",
        )
    assert len(events) == 1, "second relative's upload should link to the same event"
    assert [d["value"] for d in dates] == ["1992", "1993"]
    assert dates[0]["conflict_group"] is not None
    assert dates[0]["conflict_group"] == dates[1]["conflict_group"]
    assert media[0]["n"] == 3  # two photos + one voice note


def test_alias_merge_and_unconfirmed_person(test_db, pool, logger):
    import orchestrator

    family, base = load_family(test_db, "fam-russo")
    with pool.connection() as conn:
        ids = seed_family(conn, family, base)
        items = [
            register(conn, family, base, memory(family, k)["uploads"][0], with_audio=False)
            for k in ("r01", "r06")
        ]
    for item in items:
        assert orchestrator.process_item(pool, item, logger) == "done"
    with pool.connection() as conn:
        joseph = db.fetch_one(
            conn,
            "SELECT * FROM people WHERE family_id = %(family_id)s AND id = %(id)s",
            family_id="fam-russo",
            id=ids["Joseph Russo"],
        )
        vito = db.fetch_one(
            conn,
            "SELECT * FROM people WHERE family_id = %(family_id)s "
            "AND canonical_name = 'Nonno Vito'",
            family_id="fam-russo",
        )
        people_count = db.fetch_one(
            conn,
            "SELECT count(*) AS n FROM people WHERE family_id = %(family_id)s",
            family_id="fam-russo",
        )
    assert "Grandpa Joe" in joseph["aliases"]
    assert vito is not None and vito["needs_confirmation"] is True
    assert people_count["n"] == len(family["people"]) + 1  # only Nonno Vito was added


def test_bad_item_fails_without_stopping_batch(test_db, pool, logger):
    import orchestrator

    family, base = load_family(test_db, "fam-marsh")
    with pool.connection() as conn:
        seed_family(conn, family, base)
        good = register(conn, family, base, memory(family, "h02")["uploads"][0])
        bad = db.execute(
            conn,
            """INSERT INTO media_items (family_id, kind, uri, sha256, family_notes, source)
               VALUES (%(family_id)s, 'photo', 'file:///nope/missing.jpg', 'x',
                       %(notes)s, 'upload') RETURNING id""",
            family_id="fam-marsh",
            notes=json.dumps({"uploader_name": "Kate Marsh", "notes": "Missing file."}),
        )
    pending = orchestrator.pending_uploads(pool)
    assert set(pending) == {good, str(bad["id"])}
    results = {i: orchestrator.process_item(pool, i, logger) for i in pending}
    assert results == {good: "done", str(bad["id"]): "failed"}
    with pool.connection() as conn:
        row = db.fetch_one(
            conn,
            "SELECT status, error FROM media_items WHERE family_id = %(family_id)s AND id = %(id)s",
            family_id="fam-marsh",
            id=bad["id"],
        )
    assert row["status"] == "failed" and "FileNotFoundError" in row["error"]


def test_service_runs_batch_then_processes_new_uploads(test_db):
    from fastapi.testclient import TestClient

    family, base = load_family(test_db, "fam-marsh")
    with db.connect(test_db) as conn:
        seed_family(conn, family, base)
        db.execute_global(
            conn,
            """INSERT INTO pipeline_runs (data_version, git_commit)
                                   VALUES ('syn-test', 'test')""",
        )
        register(conn, family, base, memory(family, "h03")["uploads"][0])
    import main

    with TestClient(main.app) as client:
        health = client.get("/health").json()
        assert health["startup_batch"] == {"processed": 1, "failed": 0}
        with db.connect(test_db) as conn:
            new_item = register(conn, family, base, memory(family, "h04")["uploads"][0])
        response = client.post(f"/process/{new_item}")
        assert response.status_code == 202
        assert client.post("/process/not-a-uuid").status_code == 404
    with db.connect(test_db) as conn:
        statuses = db.fetch_all(
            conn,
            "SELECT status FROM media_items WHERE family_id = %(family_id)s",
            family_id="fam-marsh",
        )
        run = db.fetch_one_global(conn, "SELECT counts FROM pipeline_runs")
    assert {s["status"] for s in statuses} == {"done"}
    assert run["counts"]["processed"] == 1


def test_real_mode_respects_family_consent(test_db, pool, logger, monkeypatch):
    """MOCK_MODELS=false, but the family has not consented: no API call, item still done."""
    import models
    import orchestrator

    monkeypatch.setattr(test_db, "mock_models", False)

    def no_client():
        raise AssertionError("external API must not be called without consent")

    monkeypatch.setattr(models, "_client", no_client)
    family, base = load_family(test_db, "fam-marsh")
    with pool.connection() as conn:
        seed_family(conn, family, base)  # families.allow_external_models defaults to false
        item = register(conn, family, base, memory(family, "h05")["uploads"][0], source="real")
    assert orchestrator.process_item(pool, item, logger) == "done"

    with pool.connection() as conn:
        db.execute_global(conn, "UPDATE families SET allow_external_models = true")
        other = register(conn, family, base, memory(family, "h06")["uploads"][0], source="real")
    assert orchestrator.process_item(pool, other, logger) == "failed"  # consent -> API attempted


def test_generated_items_replay_the_generated_cache(test_db, pool, logger):
    """Generated data reads data/cache/generated/, never the git-tracked synthetic cache."""
    import models
    import orchestrator

    family, base = load_family(test_db, "fam-marsh")
    upload = memory(family, "h02")["uploads"][0]
    photo = base / upload["photo"]["file"]
    recorded = {
        "setting": "a recorded generated-scope scene",
        "activities": ["canoeing"],
        "objects": ["canoe"],
        "num_people": 2,
        "approx_era": "1970s",
        "mood": "calm",
    }
    path = models.cache_path("generated", "describe", models.file_hash(photo), test_db.vlm_model)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(recorded))
    with pool.connection() as conn:
        seed_family(conn, family, base)
        item = register(conn, family, base, upload, source="generated")
    try:
        assert orchestrator.process_item(pool, item, logger) == "done"
    finally:
        path.unlink()
    with pool.connection() as conn:
        scene = db.fetch_one(
            conn,
            """SELECT s.* FROM scene_descriptions s JOIN media_items m ON m.id = s.media_item_id
               WHERE m.family_id = %(family_id)s""",
            family_id="fam-marsh",
        )
    assert scene["setting"] == "a recorded generated-scope scene"
