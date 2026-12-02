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
