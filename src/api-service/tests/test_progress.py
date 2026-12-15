"""Progress report cards, memory history, scheduling and the suggested date (workstream D2)."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest

import adaptive
import schedule
from reminisce_common import db
from reminisce_common.config import get_settings

pytestmark = pytest.mark.integration

NOW = datetime.now(UTC)


def _session(settings, family_id, days_ago, attempts):
    """Insert a session started `days_ago` with attempts (event_id, hint, outcome, res, ms)."""
    started = NOW - timedelta(days=days_ago)
    with db.connect(settings) as conn:
        s = db.execute(
            conn,
            """INSERT INTO sessions (family_id, kind, started_at)
               VALUES (%(family_id)s, 'adaptive', %(at)s) RETURNING id""",
            family_id=family_id,
            at=started,
        )
        for i, (event, hint, outcome, res, ms) in enumerate(attempts):
            db.execute(
                conn,
                """INSERT INTO recall_attempts (session_id, family_id, event_id, hint_level,
                                                outcome, resonance, response_latency_ms,
                                                created_at)
                   VALUES (%(s)s, %(family_id)s, %(e)s, %(h)s, %(o)s, %(r)s, %(ms)s, %(at)s)""",
                family_id=family_id,
                s=s["id"],
                e=event,
                h=hint,
                o=outcome,
                r=res,
                ms=ms,
                at=started + timedelta(minutes=i),
            )
    return str(s["id"])


@pytest.fixture
def no_recall(monkeypatch):
    """No recall-service configured: predicted p is unavailable."""
    monkeypatch.setenv("RECALL_SERVICE_URL", "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def recall(monkeypatch):
    """A recall-service stand-in; set `reply` to change what it returns."""
    monkeypatch.setenv("RECALL_SERVICE_URL", "http://recall.test")
    get_settings.cache_clear()
    state = {"reply": lambda n: {"predictions": [{"p": 0.2}] * n, "model_version": "m-1"}}

    def post(url, json, timeout):
        body = state["reply"](len(json["instances"]))
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(adaptive.httpx, "post", post)
    yield state
    get_settings.cache_clear()


@pytest.fixture
def practised(client, seeded, settings):
    """fam-a: two practice sessions plus one abandoned (no cues). fam-b: none."""
    beach, party = seeded["fam-a"]["beach"][0], seeded["fam-a"]["party"][0]
    s1 = _session(
        settings,
        "fam-a",
        10,
        [(beach, 0, "unaided", "high", 2000), (party, 2, "hinted", "low", 4000)],
    )
    s2 = _session(settings, "fam-a", 5, [(beach, 1, "hinted", "medium", 3000)])
    _session(settings, "fam-a", 1, [])  # started and left without a cue
    return {"beach": beach, "party": party, "s1": s1, "s2": s2}


# --- progress -------------------------------------------------------------------------------


def test_progress_report_cards_are_pinned(client, practised, no_recall):
    body = client.get("/families/fam-a/progress").json()
    assert [c["session_id"] for c in body["sessions"]] == [practised["s1"], practised["s2"]]
    c1, c2 = body["sessions"]
    assert c1["number"] == 1 and c1["cues"] == 2 and c1["kind"] == "adaptive"
    assert c1["recall_score"] == pytest.approx((1 + 0.33) / 2)
    assert c1["hint_cost"] == 1.0 and c1["mean_hint_level"] == 1.0
    assert c1["unaided_rate"] == 0.5
    assert c1["resonance_high"] == 0.5 and c1["resonance_low"] == 0.5
    assert c1["median_latency_ms"] == 3000.0
    assert c1["coverage_ok"] is True and c1["coverage_share"] == 1.0
    assert c1["composite"] == pytest.approx(0.6 * 0.665 + 0.2 * 0.5 + 0.2 * 0.75, abs=1e-4)
    assert c2["recall_score"] == 0.67 and c2["unaided_rate"] == 0.0
    assert c2["resonance_medium"] == 1.0
    assert c2["composite"] == pytest.approx(0.6 * 0.67 + 0.2 * 0.75, abs=1e-4)

    summary = body["summary"]
    assert summary["sessions"] == 2 and summary["cues"] == 3
    assert summary["unaided_rate"] == pytest.approx(1 / 3, abs=1e-4)
    assert summary["memories"] == 2 and summary["memories_practised"] == 2
    assert summary["trend"]["unaided_rate"] == -0.5  # 0.5 -> 0.0 over two sessions
    assert summary["trend"]["mean_hint_level"] == 0.0
    assert body["message"] is None

    by_id = {m["event_id"]: m for m in body["memories"]}
    beach, party = by_id[practised["beach"]], by_id[practised["party"]]
    assert beach["attempts"] == 2 and beach["last_outcome"] == "hinted"
    assert beach["sessions_since_cued"] == 1 and party["sessions_since_cued"] == 2
    assert not beach["overdue"] and not party["overdue"]


def test_progress_empty_family_is_friendly(client, practised):
    body = client.get("/families/fam-b/progress").json()  # fam-a's sessions must not leak
    assert body["sessions"] == [] and body["message"].startswith("No practice sessions yet")
    assert body["summary"]["sessions"] == 0 and body["summary"]["unaided_rate"] is None
    assert set(body["summary"]["trend"].values()) == {None}
    assert len(body["memories"]) == 2
    assert all(m["attempts"] == 0 and m["overdue"] for m in body["memories"])


def test_progress_wording_has_no_clinical_terms(client, practised):
    text = client.get("/families/fam-b/progress").text.lower()
    assert not any(w in text for w in ("decline", "impairment", "diagnos", "dementia"))


# --- memory history -------------------------------------------------------------------------


def test_history_lists_attempts_without_a_model(client, practised, no_recall):
    body = client.get(f"/families/fam-a/memories/{practised['beach']}/history").json()
    assert [a["session_number"] for a in body["attempts"]] == [1, 2]
    assert [a["credit"] for a in body["attempts"]] == [1.0, 0.67]
    assert body["attempts"][1]["resonance"] == "medium"
    assert body["sessions_since_cued"] == 1
    assert body["p"] is None and body["model_version"] is None


def test_history_includes_predicted_p(client, practised, recall):
    body = client.get(f"/families/fam-a/memories/{practised['party']}/history").json()
    assert body["p"] == 0.2 and body["model_version"] == "m-1"


def test_history_survives_a_malformed_model_reply(client, practised, recall):
    recall["reply"] = lambda n: {"predictions": [{}] * n, "model_version": "m-1"}  # no "p"
    response = client.get(f"/families/fam-a/memories/{practised['beach']}/history")
    assert response.status_code == 200 and response.json()["p"] is None


def test_history_not_practised_yet(client, seeded, no_recall):
    body = client.get(f"/families/fam-b/memories/{seeded['fam-b']['beach'][0]}/history").json()
    assert body["attempts"] == [] and body["sessions_since_cued"] is None
    assert body["message"] == "Not practised yet."


def test_history_is_family_scoped(client, practised):
    assert client.get(f"/families/fam-b/memories/{practised['beach']}/history").status_code == 404
    assert client.get("/families/fam-a/memories/not-a-uuid/history").status_code == 404
    assert client.get("/families/nobody/progress").status_code == 404


# --- schedule -------------------------------------------------------------------------------


def test_schedule_create_list_cancel_and_link(client, practised):
    when = (NOW + timedelta(days=3)).isoformat()
    created = client.post(
        "/families/fam-a/schedule", json={"scheduled_for": when, "note": "after lunch"}
    )
    assert created.status_code == 201
    row = created.json()
    assert row["status"] == "scheduled" and row["kind"] == "adaptive"
    assert row["note"] == "after lunch" and row["session_id"] is None
    assert [r["id"] for r in client.get("/families/fam-a/schedule").json()] == [row["id"]]
    assert client.get("/families/fam-b/schedule").json() == []

    linked = client.patch(
        f"/families/fam-a/schedule/{row['id']}", json={"session_id": practised["s2"]}
    ).json()
    assert linked["session_id"] == practised["s2"] and linked["status"] == "scheduled"
    done = client.patch(f"/families/fam-a/schedule/{row['id']}", json={"status": "done"}).json()
    assert done["status"] == "done" and done["session_id"] == practised["s2"]  # link kept
    unlinked = client.patch(f"/families/fam-a/schedule/{row['id']}", json={"session_id": None})
    assert unlinked.json()["session_id"] is None
    cancelled = client.patch(f"/families/fam-a/schedule/{row['id']}", json={"status": "cancelled"})
    assert cancelled.json()["status"] == "cancelled"


def test_schedule_validation(client, seeded):
    assert client.post("/families/fam-a/schedule", json={}).status_code == 422
    bad_kind = {"scheduled_for": NOW.isoformat(), "kind": "weekly"}
    assert client.post("/families/fam-a/schedule", json=bad_kind).status_code == 422
    sid = client.post("/families/fam-a/schedule", json={"scheduled_for": NOW.isoformat()}).json()
    assert client.patch(f"/families/fam-a/schedule/{sid['id']}", json={}).status_code == 422
    bad = client.patch(f"/families/fam-a/schedule/{sid['id']}", json={"status": "maybe"})
    assert bad.status_code == 422


def test_schedule_is_family_scoped(client, practised, settings):
    row = client.post("/families/fam-a/schedule", json={"scheduled_for": NOW.isoformat()}).json()
    # Another family's plan, a malformed id, an unknown family: all 404.
    patch = {"status": "cancelled"}
    assert client.patch(f"/families/fam-b/schedule/{row['id']}", json=patch).status_code == 404
    assert client.patch("/families/fam-a/schedule/xyz", json=patch).status_code == 404
    assert client.get("/families/nobody/schedule").status_code == 404
    assert client.get("/families/nobody/schedule/suggested").status_code == 404
    when = {"scheduled_for": NOW.isoformat()}
    assert client.post("/families/nobody/schedule", json=when).status_code == 404
    # Linking another family's session is a 404 too, and leaves the plan unchanged.
    other = _session(settings, "fam-b", 0, [])
    link = client.patch(f"/families/fam-a/schedule/{row['id']}", json={"session_id": other})
    assert link.status_code == 404
    assert client.get("/families/fam-a/schedule").json()[0]["session_id"] is None


def test_public_demo_allows_scheduling_without_free_text(client, seeded, monkeypatch):
    monkeypatch.setenv("PUBLIC_DEMO", "true")
    get_settings.cache_clear()
    body = {"scheduled_for": NOW.isoformat(), "note": "hello", "created_by": "visitor"}
    row = client.post("/families/fam-a/schedule", json=body)
    get_settings.cache_clear()
    assert row.status_code == 201
    assert row.json()["note"] is None and row.json()["created_by"] is None


# --- suggested next session -----------------------------------------------------------------


def test_suggested_for_a_new_family_is_today_with_every_memory_due(client, seeded, no_recall):
    body = client.get("/families/fam-b/schedule/suggested").json()
    assert body["suggested_date"] == NOW.date().isoformat()
    assert body["last_session_at"] is None and body["model_available"] is False
    assert {m["reason"] for m in body["due"]} == {"not practised yet"}
    assert len(body["due"]) == 2


def test_suggested_for_a_family_without_memories_has_no_model_state(
    client, seeded, settings, no_recall
):
    with db.connect(settings) as conn:
        db.execute_global(conn, "INSERT INTO families (id, name) VALUES ('fam-new', 'fam-new')")
    body = client.get("/families/fam-new/schedule/suggested").json()
    assert body["due"] == [] and body["model_available"] is None
    assert body["message"].startswith("Add memories")


def test_suggested_date_is_the_local_date_late_in_the_evening(
    client, seeded, no_recall, monkeypatch
):
    # 23:30 on 2 Dec in New York is already 04:30 on 3 Dec in UTC.
    late = datetime(2026, 12, 2, 23, 30, tzinfo=ZoneInfo("America/New_York"))

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return late.astimezone(tz)

    monkeypatch.setattr(schedule, "datetime", FixedClock)
    url = "/families/fam-b/schedule/suggested"
    assert client.get(url, params={"tz": "America/New_York"}).json()["suggested_date"] == (
        "2026-12-02"
    )
    assert client.get(url).json()["suggested_date"] == "2026-12-03"  # no tz: UTC, as before
    assert client.get(url, params={"tz": "Not/AZone"}).status_code == 422


def test_suggested_respects_the_spacing_rule(client, practised, settings, no_recall):
    # Last practice 5 days ago: today is fine. Nothing overdue and no model: nothing due.
    body = client.get("/families/fam-a/schedule/suggested").json()
    assert body["suggested_date"] == NOW.date().isoformat()
    assert body["due"] == [] and body["message"].startswith("Every memory was practised")
    assert body["model_available"] is False  # still an outage when nothing is due
    # A practice session today pushes the suggestion MIN_GAP_DAYS = 2 days out.
    _session(settings, "fam-a", 0, [(practised["party"], 0, "unaided", "high", 1000)])
    body = client.get("/families/fam-a/schedule/suggested").json()
    assert body["suggested_date"] == (NOW + timedelta(days=2)).date().isoformat()


def test_suggested_flags_overdue_then_low_p(client, practised, settings, recall):
    # Three more sessions with only the beach: the party is now 5 sessions back (overdue).
    for days in (4, 3, 2):
        _session(settings, "fam-a", days, [(practised["beach"], 0, "unaided", "high", 900)])
    preds = {practised["beach"]: 0.3, practised["party"]: 0.9}

    order = sorted(preds)  # the API sends memories in graph order, which is by id
    recall["reply"] = lambda n: {
        "predictions": [{"p": preds[e]} for e in order],
        "model_version": "m-2",
    }
    body = client.get("/families/fam-a/schedule/suggested").json()
    assert body["model_available"] is True
    assert [m["event_id"] for m in body["due"]] == [practised["party"], practised["beach"]]
    assert body["due"][0]["reason"] == "not practised in the last 4 sessions"
    assert body["due"][1]["reason"].startswith("predicted recall 0.30")


def test_suggested_shows_the_next_planned_session(client, seeded, no_recall):
    soon = (NOW + timedelta(days=1)).isoformat()
    client.post("/families/fam-a/schedule", json={"scheduled_for": soon})
    body = client.get("/families/fam-a/schedule/suggested").json()
    assert body["next_scheduled"]["status"] == "scheduled"
    assert client.get("/families/fam-b/schedule/suggested").json()["next_scheduled"] is None
