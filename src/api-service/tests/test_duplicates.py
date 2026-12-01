"""Duplicate candidates: listed and decided per family, never across families."""

import pytest
from conftest import photo_bytes

import uploads

pytestmark = pytest.mark.integration


@pytest.fixture
def candidate(seeded, settings):
    """One pending pair in fam-a: its beach and party memories."""
    from reminisce_common import db

    a, b = sorted([seeded["fam-a"]["beach"][0], seeded["fam-a"]["party"][0]])
    with db.connect(settings) as conn:
        row = db.execute(
            conn,
            """INSERT INTO duplicate_candidates (family_id, event_a, event_b, similarity, signals)
               VALUES (%(family_id)s, %(a)s, %(b)s, 0.91, '{"shared_people": 1}') RETURNING id""",
            family_id="fam-a",
            a=a,
            b=b,
        )
    return str(row["id"])


def test_list_is_family_scoped(client, candidate):
    [pair] = client.get("/families/fam-a/duplicate-candidates").json()
    assert pair["id"] == candidate and pair["status"] == "pending"
    assert {pair["title_a"], pair["title_b"]} == {"fam-a beach day", "fam-a birthday party"}
    assert client.get("/families/fam-b/duplicate-candidates").json() == []
    assert client.get("/families/nope/duplicate-candidates").status_code == 404
    assert client.get("/families/fam-a/duplicate-candidates?status=same").json() == []


def test_decision_is_recorded_and_family_scoped(client, candidate):
    url = f"/duplicate-candidates/{candidate}/decision"
    body = {"decision": "different", "decided_by": "Bob A"}
    assert client.post(f"/families/fam-b{url}", json=body).status_code == 404  # not theirs
    decided = client.post(f"/families/fam-a{url}", json=body).json()
    assert decided["status"] == "different" and decided["decided_by"] == "Bob A"
    assert decided["decided_at"] is not None
    listed = client.get("/families/fam-a/duplicate-candidates?status=different").json()
    assert [c["id"] for c in listed] == [candidate]
    bad = client.post(f"/families/fam-a{url}", json={"decision": "merge", "decided_by": "B"})
    assert bad.status_code == 422
    assert (
        client.post("/families/fam-a/duplicate-candidates/x/decision", json=body).status_code == 404
    )


def test_same_photo_from_another_relative_is_a_new_item(client, monkeypatch):
    monkeypatch.setattr(uploads, "notify_processor", lambda mid: True)
    files = {"photo": ("lake.jpg", photo_bytes("maroon"), "image/jpeg")}
    first = client.post(
        "/families/fam-a/uploads",
        data={"notes": "Mom at the lake.", "uploader_name": "Bob A", "consent_store": "true"},
        files=files,
    ).json()
    second = client.post(
        "/families/fam-a/uploads",
        data={
            "notes": "I took this one at the lake.",
            "uploader_name": "Ann Focal",
            "consent_store": "true",
        },
        files=files,
    ).json()
    same_person = client.post(
        "/families/fam-a/uploads",
        data={"notes": "Mom at the lake.", "uploader_name": " bob  a ", "consent_store": "true"},
        files=files,
    ).json()
    assert first["media_item_id"] != second["media_item_id"]  # Ann's account is kept
    assert same_person["media_item_id"] == first["media_item_id"]  # same uploader: no duplicate
