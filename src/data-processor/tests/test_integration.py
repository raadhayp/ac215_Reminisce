"""Integration tests against a real Postgres: uploads become events in the graph.

Families, people and media items are inserted directly (as the collector or API would),
then the processor runs on them with mock models.
"""

import json
from pathlib import Path

import pytest

from reminisce_common import db
from reminisce_common.storage import path_to_uri, sha256_bytes, sha256_file
from reminisce_common.testing import repo_root

pytestmark = pytest.mark.integration


def load_family(settings, family_id):
    path = settings.synthetic_dir / "families" / family_id / "family.json"
    return json.loads(path.read_text()), path.parent


def seed_family(conn, family):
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
        seed_family(conn, family)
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
    assert transcript["model"] == "stub"  # mock mode, nothing recorded: not the real model's
    assert chunk["chunk_text"].startswith("Title:") and len(chunk["embedding"].to_list()) == 384
    assert {s["status"] for s in statuses} == {"done"}


def test_conflicting_year_links_and_flags(test_db, pool, logger):
    import orchestrator

    family, base = load_family(test_db, "fam-okafor")
    first, second = memory(family, "o05")["uploads"]
    with pool.connection() as conn:
        seed_family(conn, family)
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
        ids = seed_family(conn, family)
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
    # Logs carry ids, never the names families wrote. (The logger is set up once per process,
    # so read its file and keep this test's items.)
    log_file = next(h.baseFilename for h in logger.handlers if hasattr(h, "baseFilename"))
    lines = [
        line for line in Path(log_file).read_text().splitlines() if any(i in line for i in items)
    ]
    log_text = "\n".join(lines)
    assert "merged a name variant" in log_text and "created unconfirmed person" in log_text
    for name in ("Grandpa Joe", "Joseph", "Vito"):
        assert name not in log_text


def test_bad_item_fails_without_stopping_batch(test_db, pool, logger):
    import orchestrator

    family, base = load_family(test_db, "fam-marsh")
    with pool.connection() as conn:
        seed_family(conn, family)
        good = register(conn, family, base, memory(family, "h02")["uploads"][0])
        bad = db.execute(
            conn,
            """INSERT INTO media_items (family_id, kind, uri, sha256, family_notes, source)
               VALUES (%(family_id)s, 'photo', %(uri)s, 'x',
                       %(notes)s, 'upload') RETURNING id""",
            family_id="fam-marsh",
            uri=(test_db.synthetic_dir / "nope" / "missing.jpg").as_uri(),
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
        seed_family(conn, family)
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


def test_service_can_skip_the_startup_batch(test_db, monkeypatch):
    """STARTUP_BATCH=false (Cloud Run): the service listens at once and leaves pending
    uploads to the batch job."""
    from fastapi.testclient import TestClient

    from reminisce_common.config import get_settings

    family, base = load_family(test_db, "fam-marsh")
    with db.connect(test_db) as conn:
        seed_family(conn, family)
        item = register(conn, family, base, memory(family, "h03")["uploads"][0])
    monkeypatch.setenv("STARTUP_BATCH", "false")
    get_settings.cache_clear()
    import main

    with TestClient(main.app) as client:
        assert client.get("/health").json()["startup_batch"] == {"skipped": True}
    get_settings.cache_clear()
    with db.connect(test_db) as conn:
        row = db.fetch_one(
            conn,
            "SELECT status FROM media_items WHERE family_id = %(family_id)s AND id = %(id)s",
            family_id="fam-marsh",
            id=item,
        )
    assert row["status"] == "pending"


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
        seed_family(conn, family)  # families.allow_external_models defaults to false
        item = register(conn, family, base, memory(family, "h05")["uploads"][0], source="real")
    assert orchestrator.process_item(pool, item, logger) == "done"

    with pool.connection() as conn:
        db.execute_global(conn, "UPDATE families SET allow_external_models = true")
        declined = register(conn, family, base, memory(family, "h06")["uploads"][0], source="real")
        # The family allows external models, but this upload's contributor said no.
        db.execute(
            conn,
            """UPDATE media_items SET family_notes = family_notes
                   || '{"consent_store": true, "consent_external_models": false}'
               WHERE family_id = %(family_id)s AND id = %(id)s""",
            family_id="fam-marsh",
            id=declined,
        )
    assert orchestrator.process_item(pool, declined, logger) == "done"

    with pool.connection() as conn:
        other = register(conn, family, base, memory(family, "h07")["uploads"][0], source="real")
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
    path = models.cache_path("generated", "describe", sha256_file(photo), test_db.vlm_model)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(recorded))
    with pool.connection() as conn:
        seed_family(conn, family)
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


def _same_photo_upload(family, uploader, notes, approx_date):
    """fam-marsh's h02 photo, uploaded again by someone else with their own notes and date."""
    upload = dict(memory(family, "h02")["uploads"][0])
    upload.update(uploader=uploader, notes=notes, approx_date=approx_date, people_mentioned=[])
    upload.pop("voice_note", None)
    return upload


def test_same_photo_from_another_relative_links_with_their_notes(
    test_db, pool, logger, monkeypatch
):
    """Same photo + compatible dates = the same memory, even when the text differs a lot."""
    import orchestrator

    monkeypatch.setattr(test_db, "event_match_threshold", 0.999)  # only the photo rule can link
    family, base = load_family(test_db, "fam-marsh")
    first = memory(family, "h02")["uploads"][0]
    second = _same_photo_upload(
        family, "David Marsh", "Our canoe trip. I paddled, Helen read the map.", "1973"
    )
    with pool.connection() as conn:
        seed_family(conn, family)
        a = register(conn, family, base, first, with_audio=False)
        b = register(conn, family, base, second)
    assert a != b  # two items: the second account was not dropped
    assert orchestrator.process_item(pool, a, logger) == "done"
    assert orchestrator.process_item(pool, b, logger) == "done"
    with pool.connection() as conn:
        events = db.fetch_all(
            conn,
            "SELECT id FROM memory_events WHERE family_id = %(family_id)s",
            family_id="fam-marsh",
        )
        media = db.fetch_all(
            conn,
            """SELECT em.event_id, m.phash FROM event_media em JOIN media_items m
               ON m.id = em.media_item_id WHERE m.family_id = %(family_id)s""",
            family_id="fam-marsh",
        )
        dates = db.fetch_all(
            conn,
            """SELECT value FROM facts WHERE family_id = %(family_id)s AND field = 'date'
               AND verified ORDER BY value""",
            family_id="fam-marsh",
        )
    assert len(events) == 1 and len(media) == 2
    assert media[0]["phash"] and media[0]["phash"] == media[1]["phash"]
    assert [d["value"] for d in dates] == ["1972-07", "1973"]  # both accounts kept as facts


def test_same_photo_with_distant_dates_is_a_candidate_not_a_link(
    test_db, pool, logger, monkeypatch
):
    """One photo can illustrate two memories: dates far apart -> logged, not linked."""
    import orchestrator

    monkeypatch.setattr(test_db, "event_match_threshold", 0.999)
    family, base = load_family(test_db, "fam-marsh")
    first = memory(family, "h02")["uploads"][0]
    second = _same_photo_upload(
        family, "Kate Marsh", "Mom showed us this photo at her retirement party.", "2018"
    )
    with pool.connection() as conn:
        seed_family(conn, family)
        a = register(conn, family, base, first, with_audio=False)
        b = register(conn, family, base, second)
    orchestrator.process_item(pool, a, logger)
    orchestrator.process_item(pool, b, logger)
    with pool.connection() as conn:
        events = db.fetch_all(
            conn,
            "SELECT id FROM memory_events WHERE family_id = %(family_id)s",
            family_id="fam-marsh",
        )
        [cand] = db.fetch_all(
            conn,
            "SELECT * FROM duplicate_candidates WHERE family_id = %(family_id)s",
            family_id="fam-marsh",
        )
    assert len(events) == 2
    assert cand["status"] == "pending" and cand["signals"]["same_photo"] is True
    assert cand["signals"]["dates_compatible"] is False and cand["signals"]["phash_distance"] == 0


def test_a_pair_decided_different_is_never_logged_again(test_db, pool, logger, monkeypatch):
    import orchestrator

    monkeypatch.setattr(test_db, "event_match_threshold", 0.999)
    family, base = load_family(test_db, "fam-marsh")
    first = memory(family, "h02")["uploads"][0]
    second = _same_photo_upload(family, "Kate Marsh", "Mom at her retirement party.", "2018")
    with pool.connection() as conn:
        seed_family(conn, family)
        a = register(conn, family, base, first, with_audio=False)
        b = register(conn, family, base, second)
    orchestrator.process_item(pool, a, logger)
    orchestrator.process_item(pool, b, logger)
    with pool.connection() as conn:
        cand = db.fetch_one(
            conn,
            "SELECT * FROM duplicate_candidates WHERE family_id = %(family_id)s",
            family_id="fam-marsh",
        )
        db.execute(
            conn,
            """UPDATE duplicate_candidates SET status = 'different', decided_by = 'Kate'
               WHERE family_id = %(family_id)s AND id = %(id)s""",
            family_id="fam-marsh",
            id=cand["id"],
        )
        orchestrator._log_candidate(
            conn, "fam-marsh", str(cand["event_b"]), str(cand["event_a"]), 0.99, {"again": True}
        )
        after = db.fetch_all(
            conn,
            "SELECT * FROM duplicate_candidates WHERE family_id = %(family_id)s",
            family_id="fam-marsh",
        )
    assert (
        len(after) == 1 and after[0]["status"] == "different" and "again" not in after[0]["signals"]
    )


def _add_voice_note(conn, family, base, upload, photo_id):
    """A voice note added later to an existing photo (the API registers it as a child)."""
    audio = base / upload["voice_note"]["file"]
    row = db.execute(
        conn,
        """INSERT INTO media_items (family_id, kind, uri, sha256, family_notes, source,
                                    parent_media_id)
           SELECT family_id, 'audio', %(uri)s, %(sha)s, family_notes, source, id
           FROM media_items WHERE family_id = %(family_id)s AND id = %(p)s RETURNING id""",
        family_id=family["family_id"],
        uri=path_to_uri(audio),
        sha=sha256_bytes(audio.read_bytes()),
        p=photo_id,
    )
    return str(row["id"])


def _media_rows(conn, family_id):
    """{media id: status, event id, has a transcript} for one family."""
    rows = db.fetch_all(
        conn,
        """SELECT m.id::text, m.status, em.event_id::text,
                  EXISTS (SELECT 1 FROM transcripts t WHERE t.media_item_id = m.id) AS heard
           FROM media_items m LEFT JOIN event_media em ON em.media_item_id = m.id
           WHERE m.family_id = %(family_id)s""",
        family_id=family_id,
    )
    return {r["id"]: r for r in rows}


def test_voice_note_added_to_a_processed_photo_is_processed(test_db, pool, logger):
    import orchestrator

    family, base = load_family(test_db, "fam-russo")
    upload = memory(family, "r02")["uploads"][0]
    with pool.connection() as conn:
        seed_family(conn, family)
        photo = register(conn, family, base, upload, with_audio=False)
    assert orchestrator.process_item(pool, photo, logger) == "done"
    with pool.connection() as conn:
        voice = _add_voice_note(conn, family, base, upload, photo)
    assert orchestrator.pending_uploads(pool) == [voice]
    assert orchestrator.process_item(pool, voice, logger) == "done"
    with pool.connection() as conn:
        media = _media_rows(conn, "fam-russo")
        events = db.fetch_all(
            conn,
            "SELECT id FROM memory_events WHERE family_id = %(family_id)s",
            family_id="fam-russo",
        )
    assert len(events) == 1 and len(media) == 2
    assert media[voice]["status"] == "done" and media[voice]["heard"]
    assert media[voice]["event_id"] == media[photo]["event_id"]
    assert orchestrator.pending_uploads(pool) == []


def test_late_voice_note_respects_its_uploaders_no_to_outside_ai(
    test_db, pool, logger, monkeypatch
):
    """The family consents, but the relative adding a voice note said no: no API call."""
    import models
    import orchestrator

    family, base = load_family(test_db, "fam-russo")
    upload = memory(family, "r02")["uploads"][0]
    with pool.connection() as conn:
        seed_family(conn, family)
        photo = register(conn, family, base, upload, with_audio=False)
    assert orchestrator.process_item(pool, photo, logger) == "done"

    monkeypatch.setattr(test_db, "mock_models", False)

    def no_client():
        raise AssertionError("external API must not be called for a declined upload")

    monkeypatch.setattr(models, "_client", no_client)
    with pool.connection() as conn:
        db.execute_global(conn, "UPDATE families SET allow_external_models = true")
        voice = _add_voice_note(conn, family, base, upload, photo)
        db.execute(
            conn,
            """UPDATE media_items SET family_notes = family_notes
                   || '{"consent_store": true, "consent_external_models": false}'
               WHERE family_id = %(family_id)s AND id = %(id)s""",
            family_id="fam-russo",
            id=voice,
        )
    assert orchestrator.process_item(pool, voice, logger) == "done"


def test_late_voice_note_respects_the_photo_uploaders_no(test_db, pool, logger, monkeypatch):
    """The photo's scene goes into extraction: the photo uploader's no counts as well."""
    import models
    import orchestrator

    family, base = load_family(test_db, "fam-russo")
    upload = memory(family, "r02")["uploads"][0]
    with pool.connection() as conn:
        seed_family(conn, family)
        photo = register(conn, family, base, upload, with_audio=False)
        db.execute(
            conn,
            """UPDATE media_items SET family_notes = family_notes
                   || '{"consent_store": true, "consent_external_models": false}'
               WHERE family_id = %(family_id)s AND id = %(id)s""",
            family_id="fam-russo",
            id=photo,
        )
    assert orchestrator.process_item(pool, photo, logger) == "done"

    monkeypatch.setattr(test_db, "mock_models", False)

    def no_client():
        raise AssertionError("the declined photo's scene must not be sent")

    monkeypatch.setattr(models, "_client", no_client)
    with pool.connection() as conn:
        db.execute_global(conn, "UPDATE families SET allow_external_models = true")
        voice = _add_voice_note(conn, family, base, upload, photo)
    assert orchestrator.process_item(pool, voice, logger) == "done"


def test_only_stale_processing_items_are_retried(test_db, pool, logger):
    """Another instance may still be working on a fresh `processing` item: leave it alone."""
    import orchestrator

    family, base = load_family(test_db, "fam-russo")
    with pool.connection() as conn:
        seed_family(conn, family)
        fresh, stale = (
            register(conn, family, base, memory(family, k)["uploads"][0], with_audio=False)
            for k in ("r01", "r02")
        )
        for item, age in ((fresh, "1 minute"), (stale, "1 hour")):  # default lease: 15 minutes
            db.execute(
                conn,
                """UPDATE media_items SET status = 'processing',
                          updated_at = now() - %(age)s::interval
                   WHERE family_id = %(family_id)s AND id = %(id)s""",
                family_id="fam-russo",
                id=item,
                age=age,
            )
    assert orchestrator.pending_uploads(pool) == [stale]
    assert orchestrator.process_item(pool, fresh, logger) == "processing"  # leased elsewhere
    with pool.connection() as conn:
        status = _media_rows(conn, "fam-russo")[fresh]["status"]
    assert status == "processing"


def test_a_child_of_a_photo_leased_elsewhere_is_skipped(test_db, pool, logger):
    """A voice note added while another instance processes its photo waits for the photo."""
    import orchestrator

    family, base = load_family(test_db, "fam-russo")
    upload = memory(family, "r02")["uploads"][0]
    with pool.connection() as conn:
        seed_family(conn, family)
        photo = register(conn, family, base, upload, with_audio=False)
        db.execute(
            conn,
            """UPDATE media_items SET status = 'processing', updated_at = now()
               WHERE family_id = %(family_id)s AND id = %(id)s""",
            family_id="fam-russo",
            id=photo,
        )
        voice = _add_voice_note(conn, family, base, upload, photo)
    assert orchestrator.process_item(pool, voice, logger) == "processing"
    with pool.connection() as conn:
        media = _media_rows(conn, "fam-russo")
    assert media[photo]["status"] == "processing" and media[voice]["status"] == "pending"


def test_a_done_item_is_not_processed_again(test_db, pool, logger):
    import orchestrator

    family, base = load_family(test_db, "fam-russo")
    with pool.connection() as conn:
        seed_family(conn, family)
        item = register(conn, family, base, memory(family, "r02")["uploads"][0])
    assert orchestrator.process_item(pool, item, logger) == "done"
    assert orchestrator.process_item(pool, item, logger) == "done"
    with pool.connection() as conn:
        counts = db.fetch_one(
            conn,
            """SELECT (SELECT count(*) FROM memory_events WHERE family_id = %(family_id)s) AS e,
                      (SELECT count(*) FROM facts WHERE family_id = %(family_id)s) AS f""",
            family_id="fam-russo",
        )
    assert counts["e"] == 1 and counts["f"] > 0


def test_a_fact_conflicting_with_two_facts_makes_one_group(test_db, pool, logger):
    """'1975' disagrees with both '1967' and '1967-07' (which agree): one group of three."""
    import orchestrator
    from reminisce_common.schemas import Fact
    from steps import link

    family, base = load_family(test_db, "fam-russo")
    with pool.connection() as conn:
        seed_family(conn, family)
        item = register(conn, family, base, memory(family, "r02")["uploads"][0], with_audio=False)
        event = db.execute(
            conn,
            """INSERT INTO memory_events (family_id, title, summary)
               VALUES (%(family_id)s, 'Lake', 'At the lake.')
               RETURNING id::text""",
            family_id="fam-russo",
        )["id"]
        for value in ("1967", "1967-07"):
            db.execute(
                conn,
                """INSERT INTO facts (family_id, event_id, field, value, source, verified)
                   VALUES (%(family_id)s, %(e)s, 'date', %(v)s, 'family_upload', true)""",
                family_id="fam-russo",
                e=event,
                v=value,
            )
        new = Fact(field="date", value="1975", source="family_upload", verified=True)
        match = link.EventCandidate(event, 1.0, None, frozenset())
        orchestrator._merge_into_event(
            conn, "fam-russo", match, [new], item, None, None, logger, {}
        )
        groups = db.fetch_all(
            conn,
            """SELECT conflict_group, count(*) AS n FROM facts
               WHERE family_id = %(family_id)s GROUP BY conflict_group""",
            family_id="fam-russo",
        )
    assert [(g["conflict_group"] is not None, g["n"]) for g in groups] == [(True, 3)]


def test_two_new_facts_conflicting_with_one_fact_share_its_group(test_db, pool, logger):
    """'1992' and '1993' both disagree with the stored '1991': one group of three, not a
    one-member group and an ungrouped conflict."""
    import orchestrator
    from reminisce_common.schemas import Fact
    from steps import link

    family, base = load_family(test_db, "fam-russo")
    with pool.connection() as conn:
        seed_family(conn, family)
        item = register(conn, family, base, memory(family, "r02")["uploads"][0], with_audio=False)
        event = db.execute(
            conn,
            """INSERT INTO memory_events (family_id, title, summary)
               VALUES (%(family_id)s, 'Lake', 'At the lake.') RETURNING id::text""",
            family_id="fam-russo",
        )["id"]
        db.execute(
            conn,
            """INSERT INTO facts (family_id, event_id, field, value, source, verified)
               VALUES (%(family_id)s, %(e)s, 'date', '1991', 'family_upload', true)""",
            family_id="fam-russo",
            e=event,
        )
        new = [
            Fact(field="date", value=v, source="family_upload", verified=True)
            for v in ("1992", "1993")
        ]
        match = link.EventCandidate(event, 1.0, None, frozenset())
        orchestrator._merge_into_event(conn, "fam-russo", match, new, item, None, None, logger, {})
        groups = db.fetch_all(
            conn,
            """SELECT conflict_group, count(*) AS n FROM facts
               WHERE family_id = %(family_id)s GROUP BY conflict_group""",
            family_id="fam-russo",
        )
    assert [(g["conflict_group"] is not None, g["n"]) for g in groups] == [(True, 3)]


def _media_flags(pool, family_id):
    with pool.connection() as conn:
        return db.fetch_all(
            conn,
            "SELECT * FROM media_flags WHERE family_id = %(family_id)s",
            family_id=family_id,
        )


def _swapped(a, b):
    """Upload a's photo carrying upload b's voice note and notes."""
    return {**b, "photo": a["photo"]}


@pytest.fixture
def recorded(test_db, monkeypatch):
    """Replay the seed set's recorded model responses (the stubs describe every photo alike)."""
    monkeypatch.setattr(test_db, "cache_dir", repo_root() / "data" / "cache")


@pytest.mark.parametrize("swap", [True, False])
def test_swapped_voice_notes_flag_both_photos(test_db, pool, logger, recorded, swap):
    """Two photos whose voice notes fit each other better go on the review list; a genuine
    pair does not. The first photo has nothing to compare with; the second checks both."""
    import orchestrator

    family, base = load_family(test_db, "fam-russo")
    a, b = memory(family, "r01")["uploads"][0], memory(family, "r02")["uploads"][0]
    if swap:
        a, b = _swapped(a, b), _swapped(b, a)
    with pool.connection() as conn:
        seed_family(conn, family)
        photos = [register(conn, family, base, a), register(conn, family, base, b)]
        no_voice = register(conn, family, base, memory(family, "r03")["uploads"][0], False)
    for item in (*photos, no_voice):
        assert orchestrator.process_item(pool, item, logger) == "done"
    flags = _media_flags(pool, "fam-russo")
    assert sorted(str(f["media_item_id"]) for f in flags) == (sorted(photos) if swap else [])
    assert all(0 < f["score"] < 1 and f["status"] == "pending" for f in flags)


def test_media_check_never_compares_across_families(test_db, pool, logger, recorded):
    """The same swap split over two families flags nothing: each family has a single photo
    with a voice note, and a photo is only ever compared with its own family's photos."""
    import orchestrator

    family, base = load_family(test_db, "fam-russo")
    other = {**family, "family_id": "fam-russo-2"}
    a, b = memory(family, "r01")["uploads"][0], memory(family, "r02")["uploads"][0]
    with pool.connection() as conn:
        seed_family(conn, family)
        seed_family(conn, other)
        photos = [
            register(conn, family, base, _swapped(a, b)),
            register(conn, other, base, _swapped(b, a)),
        ]
    for item in photos:
        assert orchestrator.process_item(pool, item, logger) == "done"
    assert _media_flags(pool, "fam-russo") == _media_flags(pool, "fam-russo-2") == []


def test_non_latin_names_resolve_to_different_people(test_db, pool, logger):
    """Names in other scripts must neither crash resolution nor merge into one person."""
    import orchestrator

    family = {
        "family_id": "fam-u",
        "family_name": "U",
        "people": [
            {"name": "李小龙", "relationship": "self", "birth_year": 1950, "is_focal": True},
            {"name": "王芳", "relationship": "daughter", "birth_year": 1975},
        ],
    }
    with pool.connection() as conn:
        ids = seed_family(conn, family)
        resolved = orchestrator.resolve_mentions(
            conn, "fam-u", ["李小龙", "王芳", "Ольга"], logger, "item"
        )
    assert resolved["李小龙"] == ids["李小龙"] and resolved["王芳"] == ids["王芳"]
    assert resolved["Ольга"] not in ids.values()  # a new, unconfirmed person


def test_a_linked_upload_does_not_repeat_model_facts(test_db, pool, logger):
    """A second upload linked to an event adds no copy of a model fact the event has."""
    import orchestrator
    from reminisce_common.schemas import Fact
    from steps import link

    family, base = load_family(test_db, "fam-russo")
    with pool.connection() as conn:
        seed_family(conn, family)
        item = register(conn, family, base, memory(family, "r02")["uploads"][0], with_audio=False)
        event = db.execute(
            conn,
            """INSERT INTO memory_events (family_id, title, summary)
               VALUES (%(family_id)s, 'Lake', 'At the lake.') RETURNING id::text""",
            family_id="fam-russo",
        )["id"]
        db.execute(
            conn,
            """INSERT INTO facts (family_id, event_id, field, value, source, verified)
               VALUES (%(family_id)s, %(e)s, 'detail', 'a rowing boat', 'vlm', false)""",
            family_id="fam-russo",
            e=event,
        )
        new = [
            Fact(field="detail", value="A rowing boat", source="vlm", verified=False),
            Fact(field="detail", value="a picnic", source="vlm", verified=False),
        ]
        match = link.EventCandidate(event, 1.0, None, frozenset())
        orchestrator._merge_into_event(conn, "fam-russo", match, new, item, None, None, logger, {})
        values = db.fetch_all(
            conn,
            "SELECT value FROM facts WHERE family_id = %(family_id)s ORDER BY value",
            family_id="fam-russo",
        )
    assert [v["value"] for v in values] == ["a picnic", "a rowing boat"]


def test_recorded_outputs_keep_the_real_model_name(test_db, pool, logger, recorded):
    """A replayed real response is stored under the model that produced it, not as a stub."""
    import orchestrator

    family, base = load_family(test_db, "fam-russo")
    with pool.connection() as conn:
        seed_family(conn, family)
        item = register(conn, family, base, memory(family, "r02")["uploads"][0])
    assert orchestrator.process_item(pool, item, logger) == "done"
    with pool.connection() as conn:
        rows = db.fetch_all(
            conn,
            """SELECT t.model FROM transcripts t JOIN media_items m ON m.id = t.media_item_id
               WHERE m.family_id = %(family_id)s
               UNION ALL
               SELECT s.model FROM scene_descriptions s JOIN media_items m ON m.id = s.media_item_id
               WHERE m.family_id = %(family_id)s""",
            family_id="fam-russo",
        )
    assert sorted(r["model"] for r in rows) == sorted([test_db.transcribe_model, test_db.vlm_model])


def test_a_new_upload_never_undoes_a_family_review(test_db, pool, logger, monkeypatch):
    """Data integrity (c): re-running a done item, and a later upload linked to a reviewed
    memory, keep the family's confirmation verified and its rejection out of the chunk, and
    the stored embedding is the embedding of the new chunk text."""
    import numpy as np

    import orchestrator
    from reminisce_common.embeddings import embed

    monkeypatch.setattr(test_db, "event_match_threshold", 0.999)  # only the photo rule links
    family, base = load_family(test_db, "fam-marsh")
    second = _same_photo_upload(family, "David Marsh", "Our canoe trip on the lake.", "1973")
    p = {"family_id": "fam-marsh"}
    with pool.connection() as conn:
        people = seed_family(conn, family)
        a = register(conn, family, base, memory(family, "h02")["uploads"][0], with_audio=False)
        b = register(conn, family, base, second, with_audio=False)
    assert orchestrator.process_item(pool, a, logger) == "done"

    def one(conn, sql, **params):
        return db.fetch_one(conn, sql, **p, **params)

    reviewer = people["David Marsh"]
    with pool.connection() as conn:
        event = one(conn, "SELECT id::text FROM memory_events WHERE family_id = %(family_id)s")
        event = event["id"]
        guess = {
            v: db.execute(
                conn,
                """INSERT INTO facts (family_id, event_id, field, value, source)
                   VALUES (%(family_id)s, %(e)s, %(f)s, %(v)s, 'vlm') RETURNING id::text""",
                e=event,
                f=f,
                v=v,
                **p,
            )["id"]
            for f, v in (("detail", "a red canoe"), ("place", "Lakeview"))
        }
        # The processor fills the event's place from a model guess when nobody typed one.
        db.execute(
            conn,
            "UPDATE memory_events SET place = 'Lakeview' WHERE family_id = %(family_id)s",
            **p,
        )
        # What the review API writes: a verified family copy for a confirm, a row for a reject.
        copy = db.execute(
            conn,
            """INSERT INTO facts (family_id, event_id, field, value, source, source_person_id,
                                  verified)
               VALUES (%(family_id)s, %(e)s, 'detail', 'a red canoe', 'family_upload', %(r)s,
                       true) RETURNING id::text""",
            e=event,
            r=reviewer,
            **p,
        )["id"]
        for value, decision, confirmed in (
            ("a red canoe", "confirm", copy),
            ("Lakeview", "reject", None),
        ):
            db.execute(
                conn,
                """INSERT INTO fact_reviews (family_id, fact_id, decision, reviewer_person_id,
                                             confirmed_fact_id)
                   VALUES (%(family_id)s, %(f)s, %(d)s, %(r)s, %(c)s)""",
                f=guess[value],
                d=decision,
                r=reviewer,
                c=confirmed,
                **p,
            )
    count = "SELECT count(*) AS n FROM facts WHERE family_id = %(family_id)s"
    with pool.connection() as conn:
        before = one(conn, count)["n"]
    assert orchestrator.process_item(pool, a, logger) == "done"  # already done: not redone
    with pool.connection() as conn:
        assert one(conn, count)["n"] == before
    assert orchestrator.process_item(pool, b, logger) == "done"  # links to the same memory
    with pool.connection() as conn:
        events = db.fetch_all(
            conn, "SELECT id::text FROM memory_events WHERE family_id = %(family_id)s", **p
        )
        kept = one(
            conn, "SELECT * FROM facts WHERE family_id = %(family_id)s AND id = %(i)s", i=copy
        )
        models = db.fetch_all(
            conn,
            """SELECT verified, retired_at FROM facts
               WHERE family_id = %(family_id)s AND id = ANY(%(ids)s::uuid[])""",
            ids=list(guess.values()),
            **p,
        )
        chunk = one(conn, "SELECT * FROM memory_chunks WHERE family_id = %(family_id)s")
    assert [e["id"] for e in events] == [event]
    assert kept["verified"] and kept["retired_at"] is None and kept["value"] == "a red canoe"
    assert [(m["verified"], m["retired_at"]) for m in models] == [(False, None)] * 2
    text = chunk["chunk_text"]
    assert "- detail: a red canoe" in text and "Lakeview" not in text
    assert "- date: 1973" in text  # the new upload did reach the rebuilt chunk
    [expected] = embed([text])
    assert np.allclose(chunk["embedding"].to_numpy(), expected, atol=1e-5)
