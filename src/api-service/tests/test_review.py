"""Family review: the queue, fact decisions, person confirmation, and upload consent."""

import pytest
from conftest import photo_bytes

import sessions
import uploads
from reminisce_common import db
from reminisce_common.config import get_settings
from reminisce_common.features import memory_infos_from_graph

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

    assert _review(client, "fam-a", a["guess"], "confirm", a["relative"]).status_code == 409
    copies = _all(
        settings,
        """SELECT id FROM facts WHERE family_id = %(family_id)s AND verified
             AND value = 'SECRET GUESS'""",
        "fam-a",
    )
    assert len(copies) == 1
    assert (
        len(_all(settings, "SELECT id FROM fact_reviews WHERE family_id = %(family_id)s", "fam-a"))
        == 1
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


def _undo(client, fam, fact_id, reviewer):
    return client.post(
        f"/families/{fam}/facts/{fact_id}/review/undo", json={"reviewer_person_id": reviewer}
    )


def _hints(settings, fam, event_id):
    with db.connect(settings) as conn:
        return " ".join(h["text"] for h in sessions.cue_payload(conn, fam, event_id)["hints"])


def test_undo_confirm_retires_the_copy_and_requeues_the_fact(client, ids, settings):
    a = ids["fam-a"]
    copy = _review(client, "fam-a", a["guess"], "confirm", a["relative"]).json()
    [recent] = client.get("/families/fam-a/review").json()["recently_confirmed"]
    assert recent["id"] == a["guess"]
    assert recent["latest_review"]["reviewer_person_id"] == a["relative"]

    undone = _undo(client, "fam-a", a["guess"], a["relative"])
    assert undone.status_code == 200, undone.text
    assert undone.json()["undone_decision"] == "confirm"
    assert undone.json()["retired_fact_id"] == copy["confirmed_fact_id"]

    queue = client.get("/families/fam-a/review").json()
    assert [f["id"] for f in queue["unverified_facts"]] == [a["guess"]]
    assert queue["unverified_facts"][0]["latest_review"]["decision"] == "undo"
    assert queue["recently_confirmed"] == []
    rows = _all(
        settings,
        """SELECT verified, retired_at, retired_reason FROM facts
           WHERE family_id = %(family_id)s AND value = 'SECRET GUESS'""",
        "fam-a",
    )
    assert len(rows) == 2  # the copy is retired, not deleted
    assert [r for r in rows if r["verified"] and r["retired_at"] is None] == []
    assert {r["retired_reason"] for r in rows if r["verified"]} == {"undone"}
    assert "SECRET GUESS" not in _chunk(settings, "fam-a", a["beach"])
    assert "SECRET GUESS" not in _hints(settings, "fam-a", a["beach"])
    beach = client.get(f"/families/fam-a/memories/{a['beach']}").json()
    assert "SECRET GUESS" not in {f["value"] for f in beach["facts"]["verified"]}
    decisions = _all(
        settings,
        "SELECT decision FROM fact_reviews WHERE family_id = %(family_id)s ORDER BY created_at",
        "fam-a",
    )
    assert [d["decision"] for d in decisions] == ["confirm", "undo"]

    # Undoing twice is refused (409); confirming again makes a new copy.
    assert _undo(client, "fam-a", a["guess"], a["relative"]).status_code == 409
    again = _review(client, "fam-a", a["guess"], "confirm", a["relative"]).json()
    assert again["confirmed_fact_id"] != copy["confirmed_fact_id"]
    assert "- detail: SECRET GUESS" in _chunk(settings, "fam-a", a["beach"])


def _index(client, settings, fam, event_id):
    """The event's chunk as search returns it, after checking the stored embedding is the
    embedding of the stored text (no stale vector left behind by a review)."""
    import numpy as np

    from reminisce_common.embeddings import embed

    row = _one(
        settings,
        """SELECT chunk_text, embedding FROM memory_chunks
           WHERE family_id = %(family_id)s AND event_id = %(e)s""",
        fam,
        e=event_id,
    )
    [expected] = embed([row["chunk_text"]])
    assert np.allclose(row["embedding"].to_numpy(), expected, atol=1e-5)
    hits = client.post("/retrieve", json={"family_id": fam, "query": "Lakeview", "k": 5}).json()
    [hit] = [h for h in hits["results"] if h["event_id"] == event_id]
    assert hit["chunk_text"] == row["chunk_text"]
    return hit


def test_place_guess_is_labelled_until_confirmed_and_search_follows_every_decision(
    client, ids, settings
):
    """Data integrity (a) and (b): a model-guessed place on the event is marked unverified in
    the chunk that search returns and Ask sends to the model, becomes plain only once a
    family member confirms it, and every decision re-embeds the chunk in the same request."""
    import chat
    from reminisce_common.schemas import RetrievedMemory

    a = ids["fam-a"]
    with db.connect(settings) as conn:
        # Nobody typed a place for this memory, so the processor used the model's guess.
        db.execute(
            conn,
            "DELETE FROM facts WHERE family_id = %(family_id)s AND field = 'place'",
            family_id="fam-a",
        )
        guess = db.execute(
            conn,
            """INSERT INTO facts (family_id, event_id, field, value, source)
               VALUES (%(family_id)s, %(e)s, 'place', 'Lakeview', 'vlm') RETURNING id::text""",
            family_id="fam-a",
            e=a["beach"],
        )["id"]
        db.execute(
            conn,
            "UPDATE memory_events SET place = 'Lakeview' WHERE family_id = %(family_id)s"
            " AND id = %(id)s",
            family_id="fam-a",
            id=a["beach"],
        )

    def step(decision, url_suffix=""):
        r = client.post(
            f"/families/fam-a/facts/{guess}/review{url_suffix}",
            json={"decision": decision, "reviewer_person_id": a["relative"]},
        )
        assert r.status_code in (200, 201), r.text
        hit = _index(client, settings, "fam-a", a["beach"])
        prompt = chat.model_input("Where was the party?", [RetrievedMemory(**hit)])
        return hit["chunk_text"], prompt, _hints(settings, "fam-a", a["beach"])

    text, prompt, hints = step("unsure")
    assert "Place: Lakeview (unverified)" in text and "- place: Lakeview" not in text
    assert "Lakeview (unverified)" in prompt and "Lakeview" not in hints

    text, prompt, hints = step("confirm")
    assert "- place: Lakeview" in text and "Place: Lakeview\n" in text
    assert "Lakeview (unverified)" not in prompt and "This was at Lakeview" in hints

    text, prompt, hints = step("undo", "/undo")
    assert "Place: Lakeview (unverified)" in text and "- place: Lakeview" not in text
    assert "Lakeview" not in hints

    text, prompt, hints = step("reject")
    assert "Lakeview" not in text and "Lakeview" not in prompt and "Place: unknown" in text
    model = _one(
        settings,
        "SELECT verified, source FROM facts WHERE family_id = %(family_id)s AND id = %(id)s",
        "fam-a",
        id=guess,
    )
    assert (model["verified"], model["source"]) == (False, "vlm")  # the guess row never changes


def test_confirming_twice_is_refused_so_one_undo_requeues_the_fact(client, ids):
    a = ids["fam-a"]
    assert _review(client, "fam-a", a["guess"], "confirm", a["relative"]).status_code == 201
    second = _review(client, "fam-a", a["guess"], "confirm", a["relative"])
    assert second.status_code == 409, second.text

    undone = _undo(client, "fam-a", a["guess"], a["relative"])
    assert undone.status_code == 200, undone.text
    assert undone.json()["retired_fact_id"] is not None
    queue = client.get("/families/fam-a/review").json()
    assert [f["id"] for f in queue["unverified_facts"]] == [a["guess"]]
    assert queue["recently_confirmed"] == []


def test_undo_reject_puts_the_value_back_in_the_queue(client, ids):
    a = ids["fam-a"]
    _review(client, "fam-a", a["guess"], "reject", a["relative"])
    assert _undo(client, "fam-a", a["guess"], a["relative"]).json()["retired_fact_id"] is None
    [queued] = client.get("/families/fam-a/review").json()["unverified_facts"]
    assert queued["latest_review"]["decision"] == "undo"


def test_undo_never_retires_a_fact_the_family_gave(client, ids, settings):
    """Confirming a value the family already gave points at their fact; undo leaves it."""
    a = ids["fam-a"]
    with db.connect(settings) as conn:
        model = db.execute(
            conn,
            """INSERT INTO facts (family_id, event_id, field, value, source)
               VALUES (%(family_id)s, %(e)s, 'place', 'Sandy Beach', 'vlm') RETURNING id::text""",
            family_id="fam-a",
            e=a["beach"],
        )["id"]
    _review(client, "fam-a", model, "confirm", a["relative"])
    assert _undo(client, "fam-a", model, a["relative"]).json()["retired_fact_id"] is None
    retired = _all(
        settings,
        "SELECT id FROM facts WHERE family_id = %(family_id)s AND retired_at IS NOT NULL",
        "fam-a",
    )
    assert retired == []


def test_undo_clears_the_conflict_the_confirmation_made(client, ids, settings):
    a = ids["fam-a"]
    with db.connect(settings) as conn:
        model = db.execute(
            conn,
            """INSERT INTO facts (family_id, event_id, field, value, source)
               VALUES (%(family_id)s, %(e)s, 'date', '1982', 'vlm') RETURNING id::text""",
            family_id="fam-a",
            e=a["beach"],
        )["id"]
    _review(client, "fam-a", model, "confirm", a["relative"])
    _undo(client, "fam-a", model, a["relative"])
    conflicts = client.get("/families/fam-a/review").json()["conflicts"]
    assert [c for c in conflicts if c["event_id"] == a["beach"]] == []
    assert "family members disagree" not in _chunk(settings, "fam-a", a["beach"])
    with db.connect(settings) as conn:
        infos = {m.memory_id: m for m in memory_infos_from_graph(conn, "fam-a")}
    assert infos[a["beach"]].has_conflict is False
    assert infos[a["beach"]].verified_fact_count == 4  # date, place, two people; no copy


def test_undo_is_family_scoped_and_only_by_the_reviewer(client, ids, settings):
    a, b = ids["fam-a"], ids["fam-b"]
    assert _undo(client, "fam-a", a["guess"], a["relative"]).status_code == 409  # nothing yet
    _review(client, "fam-a", a["guess"], "confirm", a["relative"])
    # Another family cannot undo it, through its own URL or with one of its people.
    assert _undo(client, "fam-b", a["guess"], b["relative"]).status_code == 404
    assert _undo(client, "fam-a", a["guess"], b["relative"]).status_code == 400
    other = _person(settings, "fam-a", "Cousin Eve", needs_confirmation=False)
    assert _undo(client, "fam-a", a["guess"], other).status_code == 409  # not their decision
    assert client.get("/families/fam-a/review").json()["recently_confirmed"] != []


def _person(settings, fam, name, needs_confirmation=True):
    with db.connect(settings) as conn:
        return db.execute(
            conn,
            """INSERT INTO people (family_id, canonical_name, aliases, needs_confirmation)
               VALUES (%(family_id)s, %(n)s, '{Auntie}', %(c)s) RETURNING id::text""",
            family_id=fam,
            n=name,
            c=needs_confirmation,
        )["id"]


def _facts(settings, fam):
    return _all(
        settings,
        "SELECT id, verified, source FROM facts WHERE family_id = %(family_id)s ORDER BY id",
        fam,
    )


def test_merge_person_moves_everything_to_the_kept_person(client, ids, seeded, settings):
    a = ids["fam-a"]
    mystery = _person(settings, "fam-a", "Aunt Dee")
    with db.connect(settings) as conn:
        for event in (a["beach"], seeded["fam-a"]["party"][0]):
            db.execute(
                conn,
                """INSERT INTO event_people (event_id, person_id)
                   SELECT id, %(p)s FROM memory_events
                   WHERE family_id = %(family_id)s AND id = %(e)s""",
                family_id="fam-a",
                p=mystery,
                e=event,
            )
        db.execute(
            conn,
            """INSERT INTO facts (family_id, event_id, field, value, source, source_person_id)
               VALUES (%(family_id)s, %(e)s, 'detail', 'brought cake', 'transcript', %(p)s)""",
            family_id="fam-a",
            e=a["beach"],
            p=mystery,
        )
        db.execute(  # the family verified her under the name that is about to become an alias
            conn,
            """INSERT INTO facts (family_id, event_id, field, value, source, verified)
               VALUES (%(family_id)s, %(e)s, 'person', 'Aunt Dee', 'family_upload', true)""",
            family_id="fam-a",
            e=seeded["fam-a"]["party"][0],
        )
    before = _facts(settings, "fam-a")
    merged = client.post(
        f"/families/fam-a/people/{mystery}/merge", json={"into_person_id": a["relative"]}
    )
    assert merged.status_code == 200, merged.text
    assert merged.json()["canonical_name"] == "Bob A"
    assert merged.json()["aliases"] == ["Bobby", "Aunt Dee", "Auntie"]
    people = _all(
        settings, "SELECT canonical_name FROM people WHERE family_id = %(family_id)s", "fam-a"
    )
    assert "Aunt Dee" not in {p["canonical_name"] for p in people}
    fact = _one(
        settings,
        """SELECT source_person_id::text, verified FROM facts
           WHERE family_id = %(family_id)s AND value = 'brought cake'""",
        "fam-a",
    )
    assert fact == {"source_person_id": a["relative"], "verified": False}
    assert _facts(settings, "fam-a") == before  # nothing became verified
    party = _all(
        settings,
        """SELECT p.canonical_name FROM event_people ep JOIN people p ON p.id = ep.person_id
           WHERE p.family_id = %(family_id)s AND ep.event_id = %(e)s""",
        "fam-a",
        e=seeded["fam-a"]["party"][0],
    )
    assert {p["canonical_name"] for p in party} == {"Ann Focal", "Bob A"}
    people_line = _chunk(settings, "fam-a", a["beach"]).split("People: ")[1].split("\n")[0]
    assert people_line == "Ann Focal, Bob A"
    party_line = _chunk(settings, "fam-a", seeded["fam-a"]["party"][0]).split("People: ")[1]
    assert party_line.split("\n")[0] == "Ann Focal (unverified), Bob A"
    assert client.get("/families/fam-a/review").json()["people_to_confirm"] == []


def test_merge_person_is_family_scoped_and_guarded(client, ids, settings):
    a, b = ids["fam-a"], ids["fam-b"]
    mystery = _person(settings, "fam-a", "Aunt Dee")
    url = f"/people/{mystery}/merge"

    def merge(fam, into):
        return client.post(f"/families/{fam}{url}", json={"into_person_id": into}).status_code

    assert merge("fam-b", b["relative"]) == 404  # not fam-b's person
    assert merge("fam-a", b["relative"]) == 400  # never into another family's person
    assert merge("fam-a", mystery) == 400
    assert merge("fam-a", "not-a-uuid") == 400
    known = f"/families/fam-a/people/{a['relative']}/merge"
    assert client.post(known, json={"into_person_id": a["focal"]}).status_code == 409
    aliases = _one(
        settings,
        "SELECT aliases FROM people WHERE family_id = %(family_id)s AND id = %(id)s",
        "fam-b",
        id=b["relative"],
    )["aliases"]
    assert aliases == ["Bobby"]
