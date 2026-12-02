"""Family review: the queue, fact decisions, person confirmation, and upload consent."""

import pytest
from conftest import photo_bytes

import uploads
from reminisce_common import db
from reminisce_common.config import get_settings

pytestmark = pytest.mark.integration


def _one(settings, sql, family_id, **params):
    with db.connect(settings) as conn:
        return db.fetch_one(conn, sql, family_id=family_id, **params)


def _all(settings, sql, family_id, **params):
    with db.connect(settings) as conn:
        return db.fetch_all(conn, sql, family_id=family_id, **params)


@pytest.fixture
def ids(seeded, settings):
    """fam-a's model fact on the beach memory, its people, and fam-b's people."""
    out = {}
    for fam in ("fam-a", "fam-b"):
        people = _all(
            settings,
            "SELECT id::text, is_focal FROM people WHERE family_id = %(family_id)s",
            fam,
        )
        out[fam] = {
            "focal": next(p["id"] for p in people if p["is_focal"]),
            "relative": next(p["id"] for p in people if not p["is_focal"]),
            "guess": _one(
                settings,
                """SELECT id::text FROM facts
                   WHERE family_id = %(family_id)s AND value = 'SECRET GUESS'""",
                fam,
            )["id"],
            "beach": seeded[fam]["beach"][0],
        }
    return out


def _review(client, fam, fact_id, decision, reviewer):
    return client.post(
        f"/families/{fam}/facts/{fact_id}/review",
        json={"decision": decision, "reviewer_person_id": reviewer},
    )


def _chunk(settings, fam, event_id):
    return _one(
        settings,
        "SELECT chunk_text FROM memory_chunks WHERE family_id = %(family_id)s AND event_id = %(e)s",
        fam,
        e=event_id,
    )["chunk_text"]


def test_review_queue_lists_this_familys_items_only(client, ids, settings, seeded):
    with db.connect(settings) as conn:
        db.execute(
            conn,
            """INSERT INTO people (family_id, canonical_name, needs_confirmation)
               VALUES (%(family_id)s, 'Uncle Mystery', true)""",
            family_id="fam-a",
        )
        a, b = sorted([seeded["fam-a"]["beach"][0], seeded["fam-a"]["party"][0]])
        db.execute(
            conn,
            """INSERT INTO duplicate_candidates (family_id, event_a, event_b, similarity, signals)
               VALUES (%(family_id)s, %(a)s, %(b)s, 0.9, '{"shared_people": 1}')""",
            family_id="fam-a",
            a=a,
            b=b,
        )
    queue = client.get("/families/fam-a/review").json()
    [fact] = queue["unverified_facts"]
    assert fact["id"] == ids["fam-a"]["guess"] and fact["source"] == "llm_inferred"
    assert fact["event_title"] == "fam-a beach day" and fact["latest_review"] is None
    [conflict] = queue["conflicts"]
    assert conflict["field"] == "date" and {f["value"] for f in conflict["facts"]} == {
        "1990",
        "1991",
    }
    [pair] = queue["duplicate_candidates"]
    assert {pair["title_a"], pair["title_b"]} == {"fam-a beach day", "fam-a birthday party"}
    assert {pair["place_a"], pair["place_b"]} == {"Sandy Beach", "Town Hall"}
    assert [p["canonical_name"] for p in queue["people_to_confirm"]] == ["Uncle Mystery"]

    other = client.get("/families/fam-b/review").json()
    assert [f["id"] for f in other["unverified_facts"]] == [ids["fam-b"]["guess"]]
    assert other["duplicate_candidates"] == [] and other["people_to_confirm"] == []
    assert client.get("/families/nope/review").status_code == 404


def test_reviewer_must_be_a_non_focal_member_of_this_family(client, ids):
    guess = ids["fam-a"]["guess"]
    focal = _review(client, "fam-a", guess, "confirm", ids["fam-a"]["focal"])
    assert focal.status_code == 400
    assert _review(client, "fam-a", guess, "confirm", ids["fam-b"]["relative"]).status_code == 400
    assert _review(client, "fam-a", guess, "confirm", "not-a-uuid").status_code == 400
    assert _review(client, "fam-a", guess, "merge", ids["fam-a"]["relative"]).status_code == 422


def test_fact_review_is_family_scoped(client, ids, settings):
    relative_b = ids["fam-b"]["relative"]
    # fam-a's fact through fam-b's URL, with a valid fam-b reviewer: not found.
    assert _review(client, "fam-b", ids["fam-a"]["guess"], "reject", relative_b).status_code == 404
    assert _review(client, "fam-b", "not-a-uuid", "reject", relative_b).status_code == 404
    verified = _one(
        settings,
        "SELECT id::text FROM facts WHERE family_id = %(family_id)s AND verified LIMIT 1",
        "fam-b",
    )["id"]
    assert _review(client, "fam-b", verified, "reject", relative_b).status_code == 404
    assert _review(client, "nope", ids["fam-a"]["guess"], "reject", relative_b).status_code == 404


def test_confirm_adds_a_verified_family_copy_and_never_flips_the_model_fact(client, ids, settings):
    a = ids["fam-a"]
    response = _review(client, "fam-a", a["guess"], "confirm", a["relative"])
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["decision"] == "confirm" and body["confirmed_fact_id"]

    model = _one(
        settings,
        "SELECT * FROM facts WHERE family_id = %(family_id)s AND id = %(id)s",
        "fam-a",
        id=a["guess"],
    )
    copy = _one(
        settings,
        "SELECT * FROM facts WHERE family_id = %(family_id)s AND id = %(id)s",
        "fam-a",
        id=body["confirmed_fact_id"],
    )
    assert model["verified"] is False and model["source"] == "llm_inferred"
    assert copy["verified"] is True and copy["source"] == "family_upload"
    assert str(copy["source_person_id"]) == a["relative"]
    assert (copy["event_id"], copy["field"], copy["value"]) == (
        model["event_id"],
        model["field"],
        model["value"],
    )
    assert "- detail: SECRET GUESS" in _chunk(settings, "fam-a", a["beach"])
    assert client.get("/families/fam-a/review").json()["unverified_facts"] == []

    again = _review(client, "fam-a", a["guess"], "confirm", a["relative"]).json()
    assert again["confirmed_fact_id"] == body["confirmed_fact_id"]  # idempotent
    copies = _all(
        settings,
        """SELECT id FROM facts WHERE family_id = %(family_id)s AND verified
             AND value = 'SECRET GUESS'""",
        "fam-a",
    )
    assert len(copies) == 1
    assert (
        len(_all(settings, "SELECT id FROM fact_reviews WHERE family_id = %(family_id)s", "fam-a"))
        == 2
    )


def test_confirming_a_different_date_is_flagged_as_a_conflict(client, ids, settings):
    a = ids["fam-a"]
    with db.connect(settings) as conn:
        model = db.execute(
            conn,
            """INSERT INTO facts (family_id, event_id, field, value, source)
               VALUES (%(family_id)s, %(e)s, 'date', '1982', 'vlm') RETURNING id::text""",
            family_id="fam-a",
            e=a["beach"],
        )
    confirmed = _review(client, "fam-a", model["id"], "confirm", a["relative"]).json()
    groups = _all(
        settings,
        """SELECT DISTINCT conflict_group FROM facts WHERE family_id = %(family_id)s
             AND event_id = %(e)s AND field = 'date' AND verified""",
        "fam-a",
        e=a["beach"],
    )
    assert len(groups) == 1 and groups[0]["conflict_group"] is not None
    conflicts = client.get("/families/fam-a/review").json()["conflicts"]
    beach = next(c for c in conflicts if c["event_id"] == a["beach"])
    assert {f["value"] for f in beach["facts"]} == {"1980-07", "1982"}
    assert confirmed["confirmed_fact_id"] in {f["id"] for f in beach["facts"]}


def test_reject_and_unsure_only_record_and_keep_the_value_out_of_the_chunk(client, ids, settings):
    a = ids["fam-a"]
    body = _review(client, "fam-a", a["guess"], "reject", a["relative"]).json()
    assert body["decision"] == "reject" and body["confirmed_fact_id"] is None
    text = _chunk(settings, "fam-a", a["beach"])
    assert text.startswith("Title: fam-a beach day") and "SECRET GUESS" not in text  # rebuilt
    model = _one(
        settings,
        "SELECT verified FROM facts WHERE family_id = %(family_id)s AND id = %(id)s",
        "fam-a",
        id=a["guess"],
    )
    assert model["verified"] is False
    [queued] = client.get("/families/fam-a/review").json()["unverified_facts"]
    assert queued["latest_review"]["decision"] == "reject"  # shown as rejected

    unsure = _review(client, "fam-a", a["guess"], "unsure", a["relative"]).json()
    assert unsure["confirmed_fact_id"] is None
    [queued] = client.get("/families/fam-a/review").json()["unverified_facts"]
    assert queued["latest_review"]["decision"] == "unsure"
    verified = _all(
        settings,
        "SELECT id FROM facts WHERE family_id = %(family_id)s AND value = 'SECRET GUESS'",
        "fam-a",
    )
    assert len(verified) == 1  # no copy was made


def test_rejected_model_place_leaves_the_place_line(client, ids, settings):
    """The processor fills memory_events.place from a model guess; rejecting it removes it."""
    a = ids["fam-a"]
    with db.connect(settings) as conn:
        guess = db.execute(
            conn,
            """INSERT INTO facts (family_id, event_id, field, value, source, verified)
               VALUES (%(family_id)s, %(event)s, 'place', 'Lakeview', 'vlm', false)
               RETURNING id::text""",
            family_id="fam-a",
            event=a["beach"],
        )["id"]
        db.execute(
            conn,
            "UPDATE memory_events SET place = 'Lakeview' WHERE family_id = %(family_id)s"
            " AND id = %(id)s",
            family_id="fam-a",
            id=a["beach"],
        )
    assert _review(client, "fam-a", guess, "reject", a["relative"]).status_code == 201
    text = _chunk(settings, "fam-a", a["beach"])
    assert "Lakeview" not in text and "Place: unknown" in text


def test_confirm_person(client, settings):
    with db.connect(settings) as conn:
        person = db.execute(
            conn,
            """INSERT INTO people (family_id, canonical_name, needs_confirmation)
               VALUES (%(family_id)s, 'Uncle Mystery', true) RETURNING id::text""",
            family_id="fam-a",
        )
    url = f"/people/{person['id']}/confirm"
    assert client.post(f"/families/fam-b{url}").status_code == 404
    assert client.post("/families/fam-a/people/x/confirm").status_code == 404
    confirmed = client.post(f"/families/fam-a{url}").json()
    assert confirmed["needs_confirmation"] is False
    assert client.get("/families/fam-a/review").json()["people_to_confirm"] == []


def test_public_demo_blocks_review_writes(client, ids, monkeypatch):
    monkeypatch.setenv("PUBLIC_DEMO", "true")
    get_settings.cache_clear()
    try:
        a = ids["fam-a"]
        assert _review(client, "fam-a", a["guess"], "confirm", a["relative"]).status_code == 403
        assert client.post(f"/families/fam-a/people/{a['relative']}/confirm").status_code == 403
        assert client.get("/families/fam-a/review").status_code == 200
    finally:
        monkeypatch.delenv("PUBLIC_DEMO")
        get_settings.cache_clear()


def test_upload_requires_consent_and_stores_it(client, monkeypatch, settings):
    monkeypatch.setattr(uploads, "notify_processor", lambda mid: True)
    files = {"photo": ("c.jpg", photo_bytes("gray"), "image/jpeg")}
    form = {"notes": "n", "uploader_name": "Bob A"}
    for consent in ({}, {"consent_store": "false"}):
        response = client.post("/families/fam-a/uploads", data={**form, **consent}, files=files)
        assert response.status_code == 400 and "consent" in response.text
    ok = client.post(
        "/families/fam-a/uploads",
        data={**form, "consent_store": "true", "consent_external_models": "false"},
        files=files,
    )
    assert ok.status_code == 202
    notes = _one(
        settings,
        "SELECT family_notes FROM media_items WHERE family_id = %(family_id)s AND id = %(id)s",
        "fam-a",
        id=ok.json()["media_item_id"],
    )["family_notes"]
    assert notes["consent_store"] is True and notes["consent_external_models"] is False
