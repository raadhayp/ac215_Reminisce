"""Adaptive sessions with recall-service mocked, the baseline fallback, and public demo mode."""

import httpx
import pytest
from conftest import photo_bytes

import adaptive
from reminisce_common.config import get_settings

pytestmark = pytest.mark.integration


@pytest.fixture
def recall_url(monkeypatch):
    """Point the API at a (mocked) recall-service."""
    monkeypatch.setenv("RECALL_SERVICE_URL", "http://recall.test")
    monkeypatch.setenv("RECALL_TIMEOUT_S", "0.5")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def fake_recall(monkeypatch, recall_url):
    """recall-service stand-in: p = 0.65 for the first memory, 0.2 for the rest."""
    seen = []

    def post(url, json, timeout):
        seen.append((url, json))
        n = len(json["instances"])
        preds = [{"p": 0.65 if i == 0 else 0.2, "half_life_days": None} for i in range(n)]
        request = httpx.Request("POST", url)
        return httpx.Response(
            200, json={"predictions": preds, "model_version": "m-1"}, request=request
        )

    monkeypatch.setattr(adaptive.httpx, "post", post)
    return seen


def test_next_cue_uses_model_and_policy(client, seeded, fake_recall, monkeypatch):
    monkeypatch.setenv("ADAPTIVE_START_LEVELS", "spec")  # start level from p
    get_settings.cache_clear()
    body = client.get("/families/fam-a/adaptive/next-cue").json()
    first = min(ev for ev, _ in seeded["fam-a"].values())  # graph rows come ordered by id
    assert body["policy"] == "adaptive" and body["model_version"] == "m-1"
    # Both memories are overdue (never cued); 0.65 is closer to the 0.6 target than 0.2.
    assert body["event_id"] == first and body["p"] == 0.65
    assert body["start_hint_level"] == 1  # 0.5 <= p < 0.7
    assert [h["level"] for h in body["hints"]] == [0, 1, 2, 3]
    assert all("SECRET GUESS" not in h["text"] for h in body["hints"])  # verified facts only
    url, payload = fake_recall[0]
    assert url == "http://recall.test/predict"
    row = payload["instances"][0]
    assert {"connectivity", "delta_days", "sqrt_unaided", "log_delta_days"} <= set(row)


def test_start_level_zero_is_the_default(client, fake_recall, monkeypatch):
    monkeypatch.delenv("ADAPTIVE_START_LEVELS", raising=False)
    get_settings.cache_clear()
    body = client.get("/families/fam-a/adaptive/next-cue").json()
    assert body["start_hint_level"] == 0 and body["start_levels"] == "zero"


def test_adaptive_session_cues_each_memory_once(client, seeded, fake_recall):
    session = client.post("/families/fam-a/sessions", json={"kind": "adaptive"})
    assert session.status_code == 201 and session.json()["kind"] == "adaptive"
    sid = session.json()["id"]
    seen = []
    for _ in range(2):
        cue = client.get(f"/families/fam-a/adaptive/next-cue?session_id={sid}").json()
        seen.append(cue["event_id"])
        attempt = {
            "event_id": cue["event_id"],
            "hint_level": cue["start_hint_level"],
            "outcome": "hinted",
            "resonance": "medium",
        }
        saved = client.post(f"/families/fam-a/sessions/{sid}/attempts", json=attempt)
        assert saved.status_code == 201
    assert set(seen) == {ev for ev, _ in seeded["fam-a"].values()}
    assert client.get(f"/families/fam-a/adaptive/next-cue?session_id={sid}").status_code == 409
    assert client.post(f"/families/fam-a/sessions/{sid}/end", json={}).status_code == 200
    ended = client.get(f"/families/fam-a/adaptive/next-cue?session_id={sid}")
    assert ended.status_code == 409 and "ended" in ended.json()["detail"]
    # Two new sessions, one abandoned with no attempts: an empty session does not count, so
    # both memories were cued one session ago and neither is overdue yet.
    client.post("/families/fam-a/sessions", json={"kind": "adaptive"})
    sid2 = client.post("/families/fam-a/sessions", json={"kind": "adaptive"}).json()["id"]
    preds = client.get("/families/fam-a/recall-predictions").json()
    assert {m["sessions_since_cued"] for m in preds["memories"]} == {1}
    assert client.get(f"/families/fam-a/adaptive/next-cue?session_id={sid2}").status_code == 200


def test_family_isolation(client, seeded, fake_recall):
    preds = client.get("/families/fam-a/recall-predictions").json()
    assert {m["event_id"] for m in preds["memories"]} == {ev for ev, _ in seeded["fam-a"].values()}
    b_session = client.post("/families/fam-b/sessions", json={"kind": "adaptive"}).json()["id"]
    r = client.get(f"/families/fam-a/adaptive/next-cue?session_id={b_session}")
    assert r.status_code == 404
    assert client.get("/families/nope/adaptive/next-cue").status_code == 404


def test_fallback_when_recall_service_is_down(client, seeded, recall_url, monkeypatch):
    def down(url, json, timeout):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(adaptive.httpx, "post", down)
    body = client.get("/families/fam-a/adaptive/next-cue").json()
    baseline = client.get("/families/fam-a/baseline/next-cue").json()
    assert body["policy"] == "baseline_fallback" and body["p"] is None
    assert body["event_id"] == baseline["event_id"] and body["start_hint_level"] == 0
    assert client.get("/families/fam-a/recall-predictions").status_code == 503


@pytest.mark.parametrize(
    "failure",
    [
        httpx.ReadTimeout("slow"),
        httpx.HTTPStatusError(
            "500", request=httpx.Request("POST", "x"), response=httpx.Response(500)
        ),
    ],
)
def test_fallback_on_timeout_or_error(client, recall_url, monkeypatch, failure):
    def fail(url, json, timeout):
        raise failure

    monkeypatch.setattr(adaptive.httpx, "post", fail)
    assert client.get("/families/fam-a/adaptive/next-cue").json()["policy"] == "baseline_fallback"


@pytest.mark.parametrize(
    "reply",
    [
        {"predictions": [{"q": 1}], "model_version": "m-1"},  # no p
        {"predictions": [{"p": 0.5}], "model_version": "m-1"},  # too few for two memories
        {"predictions": None, "model_version": "m-1"},
        {"predictions": [{"p": "high"}, {"p": 0.2}], "model_version": "m-1"},
        {"predictions": [{"p": 1.7}, {"p": 0.2}], "model_version": "m-1"},
        {"predictions": [[0.5], [0.2]], "model_version": "m-1"},
        ["not", "an", "object"],
    ],
)
def test_fallback_on_malformed_reply(client, recall_url, monkeypatch, reply):
    """A 200 with a body we cannot use is a recall-service failure, not a 500."""

    def bad(url, json, timeout):
        return httpx.Response(200, json=reply, request=httpx.Request("POST", url))

    monkeypatch.setattr(adaptive.httpx, "post", bad)
    assert client.get("/families/fam-a/adaptive/next-cue").json()["policy"] == "baseline_fallback"
    assert client.get("/families/fam-a/recall-predictions").status_code == 503


def test_fallback_without_recall_url(client):
    # RECALL_SERVICE_URL unset: the adaptive endpoint still answers, from the baseline.
    assert client.get("/families/fam-a/adaptive/next-cue").json()["policy"] == "baseline_fallback"


def test_public_demo_blocks_writes_but_not_sessions(client, monkeypatch):
    monkeypatch.setenv("PUBLIC_DEMO", "true")
    get_settings.cache_clear()
    try:
        files = {"photo": ("a.jpg", photo_bytes(), "image/jpeg")}
        form = {"notes": "x", "uploader_name": "Bob A", "consent_store": "true"}
        r = client.post("/families/fam-a/uploads", data=form, files=files)
        assert r.status_code == 403 and "public demo" in r.json()["detail"]
        decision = {"decision": "different", "decided_by": "Bob A"}
        url = "/families/fam-a/duplicate-candidates/00000000-0000-0000-0000-000000000000/decision"
        assert client.post(url, json=decision).status_code == 403
        assert client.post("/families/fam-a/sessions", json={"kind": "adaptive"}).status_code == 201
    finally:
        get_settings.cache_clear()
