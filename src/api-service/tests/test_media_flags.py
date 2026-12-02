"""Media flags (possible photo/voice-note mismatch): listed and decided per family only."""

import pytest

pytestmark = pytest.mark.integration


@pytest.fixture
def flags_client(client):
    """The test client, with the media-flags router mounted if main.py does not mount it yet."""
    import main
    import media_flags

    if not any(
        getattr(r, "path", "") == "/families/{family_id}/media-flags" for r in main.app.routes
    ):
        main.app.include_router(media_flags.router)
    return client


@pytest.fixture
def flag(seeded, settings):
    """One pending flag on fam-a's beach photo."""
    from reminisce_common import db

    with db.connect(settings) as conn:
        row = db.execute(
            conn,
            """INSERT INTO media_flags (family_id, media_item_id, score)
               VALUES (%(family_id)s, %(m)s, 0.41) RETURNING id""",
            family_id="fam-a",
            m=seeded["fam-a"]["beach"][1],
        )
    return str(row["id"])


def test_list_is_family_scoped(flags_client, seeded, flag):
    [item] = flags_client.get("/families/fam-a/media-flags").json()
    assert item["id"] == flag and item["status"] == "pending" and item["kind"] == "media_mismatch"
    assert item["event_id"] == seeded["fam-a"]["beach"][0]
    assert item["event_title"] == "fam-a beach day" and item["score"] == pytest.approx(0.41)
    assert flags_client.get("/families/fam-b/media-flags").json() == []
    assert flags_client.get("/families/nope/media-flags").status_code == 404
    assert flags_client.get("/families/fam-a/media-flags?status=ok").json() == []


def test_decision_is_recorded_and_family_scoped(flags_client, flag):
    url = f"/media-flags/{flag}/decision"
    assert flags_client.post("/families/fam-b" + url, json={"decision": "ok"}).status_code == 404
    assert flags_client.post("/families/fam-a" + url, json={"decision": "maybe"}).status_code == 422
    done = flags_client.post("/families/fam-a" + url, json={"decision": "wrong"}).json()
    assert done["status"] == "wrong" and done["decided_at"]
    bad = "/families/fam-a/media-flags/not-a-uuid/decision"
    assert flags_client.post(bad, json={"decision": "ok"}).status_code == 404
    # A flag is answered once.
    assert flags_client.post("/families/fam-a" + url, json={"decision": "ok"}).status_code == 409


@pytest.fixture
def voice(seeded, settings):
    """A voice note on fam-a's beach photo, with what it added to the memory.

    A transcript fact made with the photo, and a later voice note whose own (verified) date
    disagrees with the family's 1980-07.
    """
    from reminisce_common import db

    event, photo = seeded["fam-a"]["beach"]
    with db.connect(settings) as conn:
        audio = db.execute(
            conn,
            """INSERT INTO media_items (family_id, kind, uri, sha256, parent_media_id, source,
                                        status)
               VALUES (%(family_id)s, 'audio', 'file:///v.webm', 'v', %(p)s, 'upload', 'done')
               RETURNING id::text""",
            family_id="fam-a",
            p=photo,
        )["id"]
        db.execute(
            conn,
            """INSERT INTO event_media (event_id, media_item_id)
               SELECT %(e)s, id FROM media_items WHERE family_id = %(family_id)s AND id = %(a)s""",
            family_id="fam-a",
            e=event,
            a=audio,
        )
        group = "00000000-0000-0000-0000-0000000000cc"
        db.execute(
            conn,
            """UPDATE facts SET conflict_group = %(g)s WHERE family_id = %(family_id)s
                 AND event_id = %(e)s AND field = 'date'""",
            family_id="fam-a",
            e=event,
            g=group,
        )
        for media, field, value, source, verified, g in [
            (photo, "place", "Lake Town", "transcript", False, None),
            (photo, "detail", "a red kite", "vlm", False, None),
            (audio, "date", "1975", "family_upload", True, group),
        ]:
            db.execute(
                conn,
                """INSERT INTO facts (family_id, event_id, media_item_id, field, value, source,
                                      verified, conflict_group)
                   VALUES (%(family_id)s, %(e)s, %(m)s, %(f)s, %(v)s, %(s)s, %(ver)s, %(g)s)""",
                family_id="fam-a",
                e=event,
                m=media,
                f=field,
                v=value,
                s=source,
                ver=verified,
                g=g,
            )
    return {"event": event, "photo": photo, "audio": audio}


def _chunk(settings, event):
    from reminisce_common import db

    with db.connect(settings) as conn:
        return db.fetch_one(
            conn,
            "SELECT chunk_text FROM memory_chunks WHERE family_id = %(family_id)s"
            " AND event_id = %(e)s",
            family_id="fam-a",
            e=event,
        )["chunk_text"]


def test_wrong_photo_detaches_the_voice_note(flags_client, flag, voice, settings):
    from reminisce_common import db
    from reminisce_common.features import memory_infos_from_graph

    done = flags_client.post(
        f"/families/fam-a/media-flags/{flag}/decision", json={"decision": "wrong"}
    )
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "wrong" and done.json()["event_id"] == voice["event"]

    with db.connect(settings) as conn:
        facts = db.fetch_all(
            conn,
            """SELECT value, retired_reason FROM facts WHERE family_id = %(family_id)s
                 AND event_id = %(e)s""",
            family_id="fam-a",
            e=voice["event"],
        )
        linked = db.fetch_all(
            conn,
            """SELECT em.media_item_id::text FROM event_media em JOIN media_items m
                 ON m.id = em.media_item_id WHERE m.family_id = %(family_id)s
                 AND em.event_id = %(e)s""",
            family_id="fam-a",
            e=voice["event"],
        )
        [info] = [
            m for m in memory_infos_from_graph(conn, "fam-a") if m.memory_id == voice["event"]
        ]
    retired = {f["value"]: f["retired_reason"] for f in facts}
    assert retired["Lake Town"] == "wrong_photo" and retired["1975"] == "wrong_photo"
    assert retired["a red kite"] is None and retired["1980-07"] is None  # not from the voice
    assert [m["media_item_id"] for m in linked] == [voice["photo"]]
    assert info.has_voice_note is False and info.has_conflict is False

    text = _chunk(settings, voice["event"])
    assert "1975" not in text and "family members disagree" not in text
    queue = flags_client.get("/families/fam-a/review").json()
    assert "Lake Town" not in {f["value"] for f in queue["unverified_facts"]}
    assert [c for c in queue["conflicts"] if c["event_id"] == voice["event"]] == []


def test_ok_only_clears_the_flag(flags_client, flag, voice, settings):
    from reminisce_common import db

    done = flags_client.post(
        f"/families/fam-a/media-flags/{flag}/decision", json={"decision": "ok"}
    )
    assert done.json()["status"] == "ok"
    assert flags_client.get("/families/fam-a/media-flags?status=pending").json() == []
    with db.connect(settings) as conn:
        retired = db.fetch_all(
            conn,
            "SELECT id FROM facts WHERE family_id = %(family_id)s AND retired_at IS NOT NULL",
            family_id="fam-a",
        )
    assert retired == []


def test_wrong_photo_in_another_family_changes_nothing_here(flags_client, flag, voice, settings):
    from reminisce_common import db

    url = f"/families/fam-b/media-flags/{flag}/decision"
    assert flags_client.post(url, json={"decision": "wrong"}).status_code == 404
    with db.connect(settings) as conn:
        retired = db.fetch_all(
            conn,
            "SELECT id FROM facts WHERE family_id = %(family_id)s AND retired_at IS NOT NULL",
            family_id="fam-a",
        )
    assert retired == []
