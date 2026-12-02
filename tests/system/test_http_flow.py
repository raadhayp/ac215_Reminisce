"""The user flows over HTTP against the running stack (mock mode): browse, search, a baseline
and an adaptive session, an upload processed end to end, and family scoping on each route.

These run against whatever database the stack has, so they only add rows (a session, an upload)
and assert relative facts, never exact counts.
"""

import io
import random
import time
import wave

from PIL import Image

FAMILY = "fam-russo"  # synthetic seed family
OTHER = "fam-marsh"  # another synthetic family, for the scoping checks


def synthetic_photo() -> bytes:
    """A 96x96 PNG of random coloured blocks: a new, never-real photo on every call."""
    img = Image.new("RGB", (8, 8))
    img.putdata([tuple(random.randrange(256) for _ in range(3)) for _ in range(64)])
    out = io.BytesIO()
    img.resize((96, 96), Image.NEAREST).save(out, format="PNG")
    return out.getvalue()


def silent_wav(seconds: int = 1, rate: int = 16000) -> bytes:
    """One second of 16-bit mono silence: a stand-in voice note."""
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\0" * (seconds * rate * 2))
    return out.getvalue()


def test_health_and_families(api):
    assert api.get("/health").json()["status"] == "ok"
    ids = {f["id"] for f in api.get("/families").json()}
    assert {FAMILY, OTHER} <= ids


def test_memories_people_and_scoping(api):
    memories = api.get(f"/families/{FAMILY}/memories").json()
    assert memories and all(m["title"] for m in memories)
    assert api.get(f"/families/{FAMILY}/people").json()
    assert api.get("/families/fam-does-not-exist/memories").status_code == 404
    # A memory of one family is not reachable through another family's path.
    assert api.get(f"/families/{OTHER}/memories/{memories[0]['id']}").status_code == 404


def test_retrieve_returns_chunk_text_from_this_family_only(api):
    body = api.post(
        "/retrieve", json={"family_id": FAMILY, "query": "a wedding in the rain", "k": 3}
    ).json()
    assert body["family_id"] == FAMILY and body["results"]
    own = {m["id"] for m in api.get(f"/families/{FAMILY}/memories").json()}
    assert all(r["event_id"] in own and r["chunk_text"] for r in body["results"])
    missing = api.post("/retrieve", json={"family_id": "fam-nope", "query": "x", "k": 3})
    assert missing.status_code == 404


def test_baseline_session_flow(api):
    session = api.post(f"/families/{FAMILY}/sessions", json={"kind": "baseline"})
    assert session.status_code == 201
    sid = session.json()["id"]
    cue = api.get(f"/families/{FAMILY}/baseline/next-cue").json()
    assert cue["mode"] == "baseline" and cue["hints"][0]["level"] == 0
    attempt = {"event_id": cue["event_id"], "hint_level": 1, "outcome": "hinted"}
    assert api.post(f"/families/{FAMILY}/sessions/{sid}/attempts", json=attempt).status_code == 201
    # The session is scoped to its family.
    assert api.post(f"/families/{OTHER}/sessions/{sid}/attempts", json=attempt).status_code == 404
    assert api.post(f"/families/{FAMILY}/sessions/{sid}/end", json={}).status_code == 200
    assert api.post(f"/families/{FAMILY}/sessions/{sid}/attempts", json=attempt).status_code == 409


def test_adaptive_cue_has_a_prediction_or_falls_back(api):
    sid = api.post(f"/families/{FAMILY}/sessions", json={"kind": "adaptive"}).json()["id"]
    cue = api.get(f"/families/{FAMILY}/adaptive/next-cue", params={"session_id": sid}).json()
    assert cue["mode"] == "adaptive"
    if cue["policy"] != "baseline_fallback":
        assert 0 <= cue["p"] <= 1 and cue["model_version"]
    api.post(f"/families/{FAMILY}/sessions/{sid}/end", json={})


def test_upload_is_processed_and_becomes_a_memory(api):
    before = {m["id"] for m in api.get(f"/families/{FAMILY}/memories").json()}
    response = api.post(
        f"/families/{FAMILY}/uploads",
        data={
            "uploader_name": "System Test",
            "notes": "An automated system-test memory: coloured squares at an imaginary lake.",
            "caption": "System test picnic",
            "consent_store": "true",
        },
        files={
            "photo": ("photo.png", synthetic_photo(), "image/png"),
            "audio": ("voice.wav", silent_wav(), "audio/wav"),
        },
    )
    assert response.status_code == 202, response.text
    media_id = response.json()["media_item_id"]
    assert response.json()["audio_item_id"]

    deadline = time.monotonic() + 120
    while True:
        status = api.get(f"/families/{FAMILY}/media/{media_id}/status").json()
        if status["status"] in ("done", "failed"):
            break
        assert time.monotonic() < deadline, f"still {status['status']} after 120 s"
        time.sleep(1)
    assert status["status"] == "done" and status["event_id"]

    after = {m["id"] for m in api.get(f"/families/{FAMILY}/memories").json()}
    assert status["event_id"] in after - before
    # The photo is served to its own family only.
    assert api.get(f"/families/{FAMILY}/media/{media_id}").status_code == 200
    assert api.get(f"/families/{OTHER}/media/{media_id}").status_code == 404
