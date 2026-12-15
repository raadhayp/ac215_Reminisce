"""API integration tests against Postgres (models and processor mocked)."""

import hashlib

import pytest
from conftest import photo_bytes

import queries
import uploads
from reminisce_common import db
from reminisce_common.images import clean_photo

pytestmark = pytest.mark.integration


def test_root_lists_entry_points(client):
    body = client.get("/").json()
    assert body == {
        "service": "api-service",
        "docs": "/docs",
        "health": "/health",
        "families": "/families",
    }


def test_health_and_runs_latest(client):
    assert client.get("/health").json()["database"] == "ok"
    run = client.get("/runs/latest").json()
    assert run["data_version"] == "syn-abc12345+gen-none+real-none"
    assert run["git_commit"] == "abc1234"


def test_retrieve_never_crosses_families(client, seeded):
    for fam in ("fam-a", "fam-b"):
        body = client.post("/retrieve", json={"family_id": fam, "query": "beach", "k": 10}).json()
        returned = {r["event_id"] for r in body["results"]}
        assert returned == {ev for ev, _ in seeded[fam].values()}
        other = "fam-b" if fam == "fam-a" else "fam-a"
        assert not returned & {ev for ev, _ in seeded[other].values()}
        assert body["results"][0]["title"] == f"{fam} beach day"
        assert body["results"][0]["chunk_text"].startswith("Title:")
    assert client.post("/retrieve", json={"family_id": "nope", "query": "x"}).status_code == 404
    assert client.post("/retrieve", json={"family_id": "fam-a", "query": ""}).status_code == 422


def test_memories_group_facts(client, seeded):
    memories = client.get("/families/fam-a/memories").json()
    assert len(memories) == 2
    beach = next(m for m in memories if m["id"] == seeded["fam-a"]["beach"][0])
    assert {f["value"] for f in beach["facts"]["unverified"]} == {"SECRET GUESS"}
    assert len(beach["facts"]["verified"]) == 5
    party = client.get(f"/families/fam-a/memories/{seeded['fam-a']['party'][0]}").json()
    assert party["facts"]["conflicts"][0]["field"] == "date"
    assert {f["value"] for f in party["facts"]["conflicts"][0]["facts"]} == {"1990", "1991"}


def test_family_scoping_returns_404(client, seeded):
    a_event, a_media = seeded["fam-a"]["beach"]
    assert client.get(f"/families/fam-b/memories/{a_event}").status_code == 404
    assert client.get(f"/families/fam-b/media/{a_media}").status_code == 404
    assert client.get(f"/families/fam-a/media/{a_media}").status_code == 200
    assert client.get("/families/fam-a/memories/not-a-uuid").status_code == 404
    assert client.get("/families/missing/people").status_code == 404
    people = client.get("/families/fam-a/people").json()
    assert people[0]["is_focal"] and {p["canonical_name"] for p in people} == {"Ann Focal", "Bob A"}
    assert {f["id"] for f in client.get("/families").json()} == {"fam-a", "fam-b"}


def test_memory_people_are_verified_only_when_a_family_member_named_them(client, seeded, settings):
    event, _ = seeded["fam-a"]["beach"]

    def verified():
        people = client.get(f"/families/fam-a/memories/{event}").json()["people"]
        return {p["name"]: p["verified"] for p in people}

    def set_person(**change):
        with db.connect(settings) as conn:
            db.execute(
                conn,
                """UPDATE facts SET value = %(value)s, source = %(source)s, verified = %(ok)s
                   WHERE family_id = %(family_id)s AND event_id = %(e)s AND field = 'person'
                     AND value IN ('Bob A', 'Bobby')""",
                family_id="fam-a",
                e=event,
                **change,
            )

    assert verified() == {"Ann Focal": True, "Bob A": True}
    set_person(value="Bobby", source="family_upload", ok=True)  # a nickname still counts
    assert verified()["Bob A"] is True
    set_person(value="Bob A", source="transcript", ok=False)  # only a voice note mentions him
    assert verified() == {"Ann Focal": True, "Bob A": False}


def test_featured_families_come_first_then_hand_made_then_generated(client, settings):
    with db.connect(settings) as conn:
        for fam, name in [
            ("gen-v3-060", "Adaeze's friends"),
            ("fam-okafor", "The Okafor family"),
            ("gen-v2-024", "The Caldwell family"),
            ("gen-v2-022", "The Doyle family"),
            ("gen-v2-023", "The Yoon family"),
        ]:
            db.execute_global(
                conn, "INSERT INTO families (id, name) VALUES (%(id)s, %(name)s)", id=fam, name=name
            )
    ids = [f["id"] for f in client.get("/families").json()]
    assert ids == [*queries.FEATURED_FAMILIES, "fam-a", "fam-b", "gen-v3-060"]


def test_upload_registers_and_notifies_processor(client, monkeypatch):
    calls = []
    monkeypatch.setattr(uploads, "notify_processor", lambda mid: calls.append(mid) or True)
    files = {
        "photo": ("lake.jpg", photo_bytes("navy"), "image/jpeg"),
        "audio": ("note.webm", b"voice bytes", "audio/webm"),
    }
    form = {
        "notes": "Mom at the lake.",
        "uploader_name": "Bob A",
        "approx_date": "1985-06",
        "people": "Ann Focal, Bob A",
        "place": "Lake Tahoe",
        "consent_store": "true",
    }
    response = client.post("/families/fam-a/uploads", data=form, files=files)
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status"] == "processing" and calls == [body["media_item_id"]]
    status = client.get(f"/families/fam-a/media/{body['media_item_id']}/status").json()
    assert status["status"] == "pending"  # processor is mocked, so nothing changed it
    again = client.post("/families/fam-a/uploads", data=form, files=files).json()
    assert again["duplicate"] is False and again["media_item_id"] == body["media_item_id"]
    assert client.get(f"/families/fam-b/media/{body['media_item_id']}/status").status_code == 404


def test_voice_note_added_to_a_processed_photo_notifies_processor(client, monkeypatch, settings):
    from reminisce_common import db

    calls = []
    monkeypatch.setattr(uploads, "notify_processor", lambda mid: calls.append(mid) or True)
    form = {"notes": "Mom at the lake.", "uploader_name": "Bob A", "consent_store": "true"}
    photo = {"photo": ("lake.jpg", photo_bytes("navy"), "image/jpeg")}
    first = client.post("/families/fam-a/uploads", data=form, files=photo).json()
    with db.connect(settings) as conn:  # the processor has finished with the photo
        db.execute(
            conn,
            "UPDATE media_items SET status = 'done' WHERE family_id = %(family_id)s",
            family_id="fam-a",
        )
    voice = {**photo, "audio": ("note.webm", b"voice bytes", "audio/webm")}
    body = client.post("/families/fam-a/uploads", data=form, files=voice).json()
    assert body["media_item_id"] == first["media_item_id"] and body["audio_item_id"]
    assert calls[-1] == body["audio_item_id"] and body["status"] == "processing"


def test_notify_processor_sends_an_id_token_only_when_an_audience_is_set(monkeypatch, settings):
    """On Cloud Run the processor is private: the API proves who it is with a Google ID token."""
    import google.oauth2.id_token

    sent = []

    def post(url, headers, timeout):
        sent.append(headers)
        return uploads.httpx.Response(202, request=uploads.httpx.Request("POST", url))

    monkeypatch.setattr(uploads.httpx, "post", post)
    monkeypatch.setattr(settings, "processor_url", "http://processor.test")
    monkeypatch.setattr(settings, "processor_audience", "")
    assert uploads.notify_processor("m1") and sent[-1] == {}  # local: no token, no metadata call
    audiences = []
    monkeypatch.setattr(
        google.oauth2.id_token,
        "fetch_id_token",
        lambda request, audience: audiences.append(audience) or "tok",
    )
    monkeypatch.setattr(settings, "processor_audience", "https://processor.run.app")
    assert uploads.notify_processor("m1")
    assert sent[-1] == {"Authorization": "Bearer tok"}
    assert audiences == ["https://processor.run.app"]


def test_notify_processor_without_a_token_leaves_the_item_pending(monkeypatch, settings):
    import google.auth.exceptions
    import google.oauth2.id_token

    def no_credentials(request, audience):
        raise google.auth.exceptions.DefaultCredentialsError("no metadata server")

    monkeypatch.setattr(google.oauth2.id_token, "fetch_id_token", no_credentials)
    monkeypatch.setattr(settings, "processor_audience", "https://processor.run.app")
    assert uploads.notify_processor("m1") is False


def test_upload_validation(client):
    bad_type = {"photo": ("x.txt", b"hello", "text/plain")}
    form = {"notes": "n", "uploader_name": "u", "consent_store": "true"}
    assert client.post("/families/fam-a/uploads", data=form, files=bad_type).status_code == 422
    photo = {"photo": ("x.jpg", photo_bytes(), "image/jpeg")}
    bad_date = {**form, "approx_date": "last summer"}
    assert client.post("/families/fam-a/uploads", data=bad_date, files=photo).status_code == 422
    assert (
        client.post("/families/fam-a/uploads", data={"notes": "n"}, files=photo).status_code == 422
    )
    disguised = {"photo": ("x.html", b"<script>", "image/png")}
    assert client.post("/families/fam-a/uploads", data=form, files=disguised).status_code == 422
    bad_audio = {**photo, "audio": ("note.exe", b"MZ", "audio/webm")}
    assert client.post("/families/fam-a/uploads", data=form, files=bad_audio).status_code == 422


def test_upload_size_limit_and_generated_names(client, monkeypatch, settings):
    monkeypatch.setattr(uploads, "notify_processor", lambda mid: True)
    monkeypatch.setattr(uploads, "MAX_PHOTO_BYTES", 10)
    form = {"notes": "n", "uploader_name": "u", "consent_store": "true"}
    big = {"photo": ("big.jpg", photo_bytes(), "image/jpeg")}
    assert client.post("/families/fam-a/uploads", data=form, files=big).status_code == 413
    monkeypatch.setattr(uploads, "MAX_PHOTO_BYTES", 15 * 1024 * 1024)
    data = photo_bytes("olive")
    sneaky = {"photo": ("../../etc/passwd.JPG", data, "image/jpeg")}
    body = client.post("/families/fam-a/uploads", data=form, files=sneaky).json()
    stored = hashlib.sha256(clean_photo(data)).hexdigest()  # named by the cleaned bytes
    assert (settings.upload_dir / "fam-a" / f"{stored}.jpg").is_file()
    assert not any("passwd" in p.name for p in settings.upload_dir.rglob("*"))
    assert client.get(f"/families/fam-a/media/{body['media_item_id']}").status_code == 200


def test_upload_must_decode_as_an_allowed_image(client, monkeypatch):
    """The name and content type are not enough: the bytes must be JPEG, PNG or WebP."""
    monkeypatch.setattr(uploads, "notify_processor", lambda mid: True)
    form = {"notes": "n", "uploader_name": "u", "consent_store": "true"}
    gif = {"photo": ("x.jpg", photo_bytes(fmt="GIF"), "image/jpeg")}  # a GIF renamed .jpg
    junk = {"photo": ("x.jpg", b"\xff\xd8 not really a jpeg", "image/jpeg")}
    for files in (gif, junk):
        response = client.post("/families/fam-a/uploads", data=form, files=files)
        assert response.status_code == 422 and "JPEG, PNG or WebP" in response.text
    png = {"photo": ("x.png", photo_bytes(fmt="PNG"), "image/png")}
    assert client.post("/families/fam-a/uploads", data=form, files=png).status_code == 202


def test_uploaded_photos_lose_exif_and_gps_before_hashing(client, monkeypatch, settings):
    """Phone photos carry GPS; the stored copy keeps only pixels, and dedup still works."""
    import io

    from PIL import Image

    monkeypatch.setattr(uploads, "notify_processor", lambda mid: True)
    image = Image.new("RGB", (80, 60), "orange")
    exif = image.getexif()
    exif[0x010F] = "PhoneMaker"
    gps = exif.get_ifd(0x8825)
    gps[1], gps[2] = "N", (42.0, 22.0, 30.0)
    raw = io.BytesIO()
    image.save(raw, "JPEG", exif=exif)
    files = {"photo": ("phone.jpg", raw.getvalue(), "image/jpeg")}
    form = {"notes": "Mom at the lake.", "uploader_name": "Bob A", "consent_store": "true"}

    first = client.post("/families/fam-a/uploads", data=form, files=files).json()
    again = client.post("/families/fam-a/uploads", data=form, files=files).json()
    assert again["media_item_id"] == first["media_item_id"]  # same original -> same item
    stored = client.get(f"/families/fam-a/media/{first['media_item_id']}").content
    assert b"Exif" not in stored and b"PhoneMaker" not in stored
    with Image.open(io.BytesIO(stored)) as kept:
        assert not kept.getexif() and kept.size == (80, 60)
    name = hashlib.sha256(stored).hexdigest()
    assert (settings.upload_dir / "fam-a" / f"{name}.jpg").is_file()


def test_processor_unreachable_leaves_item_pending(client, monkeypatch, settings):
    monkeypatch.setattr(settings, "processor_url", "http://127.0.0.1:9")
    files = {"photo": ("y.jpg", photo_bytes("teal"), "image/jpeg")}
    body = client.post(
        "/families/fam-a/uploads",
        data={"notes": "n", "uploader_name": "u", "consent_store": "true"},
        files=files,
    ).json()
    assert body["status"] == "pending"


def test_each_baseline_session_starts_at_memory_one(client, seeded):
    first = client.get("/families/fam-a/baseline/next-cue").json()
    for _ in range(2):  # two sessions in a row
        sid = client.post("/families/fam-a/sessions", json={"kind": "baseline"}).json()["id"]
        cue = client.get(f"/families/fam-a/baseline/next-cue?session_id={sid}").json()
        assert cue["position"] == 1 and cue["event_id"] == first["event_id"]
        client.post(
            f"/families/fam-a/sessions/{sid}/attempts",
            json={"event_id": cue["event_id"], "hint_level": 0},
        )
        moved = client.get(f"/families/fam-a/baseline/next-cue?session_id={sid}").json()
        assert moved["position"] == 2
        client.post(f"/families/fam-a/sessions/{sid}/end", json={})
    other = client.post("/families/fam-b/sessions", json={"kind": "baseline"}).json()["id"]
    assert client.get(f"/families/fam-a/baseline/next-cue?session_id={other}").status_code == 404


def test_baseline_session_flow(client, seeded):
    cue = client.get("/families/fam-a/baseline/next-cue").json()
    assert cue["mode"] == "baseline" and len(cue["hints"]) == 4
    text = " ".join(h["text"] for h in cue["hints"])
    assert "SECRET GUESS" not in text and "1991" not in text
    session = client.post("/families/fam-a/sessions", json={"kind": "baseline"}).json()
    attempt = client.post(
        f"/families/fam-a/sessions/{session['id']}/attempts",
        json={
            "event_id": cue["event_id"],
            "hint_level": 2,
            "outcome": "hinted",
            "resonance": "high",
        },
    )
    assert attempt.status_code == 201 and attempt.json()["resonance"] == "high"
    second = client.get("/families/fam-a/baseline/next-cue").json()
    assert second["event_id"] != cue["event_id"]  # round-robin moved on
    again = client.post(
        f"/families/fam-a/sessions/{session['id']}/attempts",
        json={"event_id": cue["event_id"], "hint_level": 0},
    )
    assert again.json()["days_since_last_attempt"] is not None
    wrong_family = client.post(
        f"/families/fam-b/sessions/{session['id']}/attempts",
        json={"event_id": cue["event_id"], "hint_level": 0},
    )
    assert wrong_family.status_code == 404
    other_event = seeded["fam-b"]["beach"][0]
    assert (
        client.post(
            f"/families/fam-a/sessions/{session['id']}/attempts",
            json={"event_id": other_event, "hint_level": 0},
        ).status_code
        == 404
    )
    ended = client.post(f"/families/fam-a/sessions/{session['id']}/end", json={}).json()
    assert ended["stop_reason"] == "completed"
    assert (
        client.post(
            f"/families/fam-a/sessions/{session['id']}/attempts",
            json={"event_id": cue["event_id"], "hint_level": 0},
        ).status_code
        == 409
    )
    assert client.post("/families/fam-a/sessions/x/end", json={}).status_code == 404


def test_attempt_records_the_start_hint_level(client, seeded):
    """The recall label needs the level a cue started at, not only where it ended."""
    sid = client.post("/families/fam-a/sessions", json={"kind": "adaptive"}).json()["id"]
    event = seeded["fam-a"]["beach"][0]
    url = f"/families/fam-a/sessions/{sid}/attempts"
    saved = client.post(url, json={"event_id": event, "hint_level": 2, "start_hint_level": 1})
    assert saved.status_code == 201 and saved.json()["start_hint_level"] == 1
    old_client = client.post(url, json={"event_id": event, "hint_level": 0})
    assert old_client.status_code == 201 and old_client.json()["start_hint_level"] is None
    later = {"event_id": event, "hint_level": 1, "start_hint_level": 2}  # cannot end below start
    assert client.post(url, json=later).status_code == 422
    out_of_range = {"event_id": event, "hint_level": 3, "start_hint_level": 4}
    assert client.post(url, json=out_of_range).status_code == 422


def test_status_never_returns_the_raw_processor_error(client, monkeypatch, settings):
    from reminisce_common import db

    monkeypatch.setattr(uploads, "notify_processor", lambda mid: True)
    files = {"photo": ("z.jpg", photo_bytes("purple"), "image/jpeg")}
    body = client.post(
        "/families/fam-a/uploads",
        data={"notes": "n", "uploader_name": "u", "consent_store": "true"},
        files=files,
    ).json()
    with db.connect(settings) as conn:
        db.execute(
            conn,
            """UPDATE media_items SET status = 'failed',
                   error = 'FileNotFoundError: /app/secret/path.jpg'
               WHERE family_id = %(family_id)s AND id = %(id)s RETURNING id""",
            family_id="fam-a",
            id=body["media_item_id"],
        )
    status = client.get(f"/families/fam-a/media/{body['media_item_id']}/status").json()
    assert status["status"] == "failed"
    assert "/app/secret" not in status["error"] and "logs" in status["error"]


def test_response_latency_is_bounded(client, seeded):
    session = client.post("/families/fam-a/sessions", json={"kind": "baseline"}).json()
    event_id = seeded["fam-a"]["beach"][0]
    url = f"/families/fam-a/sessions/{session['id']}/attempts"
    too_long = {"event_id": event_id, "hint_level": 0, "response_latency_ms": 10**10}
    assert client.post(url, json=too_long).status_code == 422
