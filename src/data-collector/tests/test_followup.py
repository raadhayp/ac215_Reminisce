"""Follow-up CLI: segmenting, rule scoring, the review round trip and the loader.

Every fixture is synthetic (made-up families "fu-a" / "fu-b"); no real pilot data is used.
"""

import csv
import datetime as dt
import json

import pytest
import yaml

import followup
import followup_llm
import followup_loader as loader
import followup_score as score
from reminisce_common import db
from reminisce_common.family_data import CollectedFamily, CollectedPerson, CollectedUpload
from reminisce_common.schemas import FamilyNotes
from reminisce_common.testing import require_database, reset_test_database

ITEMS = [
    {
        "notes": "Description: picnic at the lake\nPeople Involved: Me, Robin",
        "place": "Mirror Lake",
        "people_mentioned": ["Robin"],
        "approx_date": "2025-07",
    },
    {
        "notes": "Description: robotics contest final",
        "place": "Gym",
        "people_mentioned": ["Kasper"],
        "approx_date": "2024-03",
    },
]


def write_manifest(root, family_id="fu-a", allow=None):
    """A two-memory manifest in the pilot's format."""
    folder = root / family_id
    folder.mkdir(parents=True)
    manifest = {
        "family_id": family_id,
        **({"allow_external_models": allow} if allow is not None else {}),
        "focal_person": {"name": "Sam", "birth_year": 2004},
        "people": [],
        "items": [
            {
                **i,
                "media_file": f"media/{n}.jpg",
                "uploader_name": "Sam",
                "uploader_relationship": "self",
                "consent": True,
            }
            for n, i in enumerate(ITEMS)
        ],
    }
    (folder / "manifest.yaml").write_text(yaml.safe_dump(manifest))
    return folder


def call_from(text_by_time, pilot_id="fu-a"):
    """A transcript dict: one transcript segment per (time, text), words 0.4 s apart."""
    segs = []
    for start, text in text_by_time:
        words = [
            {"start": start + 0.4 * i, "end": start + 0.4 * i + 0.3, "word": " " + w}
            for i, w in enumerate(text.split())
        ]
        segs.append({"start": start, "end": words[-1]["end"], "text": text, "words": words})
    return {
        "pilot_id": pilot_id,
        "file_stamped_at": "2026-11-30T02:00:00Z",
        "duration_s": 120.0,
        "first_session_date": "2026-11-10",
        "segments": segs,
    }


CALL = call_from(
    [
        (0.0, "Okay so what comes to mind with this one"),
        (4.0, "That is Mirror Lake, a picnic with Robin last summer, we swam"),
        (12.0, "How strongly did that one come back a lot some or a little"),
        (19.0, "A lot"),
        (40.0, "Here is the next one what comes to mind"),
        (44.0, "Hmm I am not sure, some building"),
        (50.0, "Here's a hint you were at the gym"),
        (54.0, "Oh the robotics contest with Kasper"),
        (60.0, "How strongly did that one come back"),
        (63.0, "A little"),
    ]
)


def test_load_memories_drops_labels_and_the_focal_person(tmp_path):
    folder = write_manifest(tmp_path)
    m = score.load_memories(folder)
    assert m[0]["index"] == 1 and m[0]["people"] == ["Robin"]
    assert "Description" not in m[0]["description"]
    kinds = [u["kind"] for u in score.fact_units(m[0])]
    assert kinds == ["when", "where", "who", "what"]


def test_load_memories_skips_items_without_consent(tmp_path):
    folder = write_manifest(tmp_path)
    manifest = yaml.safe_load((folder / "manifest.yaml").read_text())
    manifest["items"][0]["consent"] = False
    (folder / "manifest.yaml").write_text(yaml.safe_dump(manifest))
    assert [m["index"] for m in score.load_memories(folder)] == [2]  # still external_ref + 1


@pytest.mark.parametrize("date", ["2019-07-15", dt.date(2019, 7, 15)])
def test_full_dates_give_year_and_month(date):
    memory = {"date": date, "place": None, "people": [], "description": ""}
    [unit] = score.fact_units(memory)
    assert unit["words"] == {"2019", "july"} and unit["label"] == "2019-07-15"


def test_draft_call_segments_assigns_and_scores(tmp_path):
    memories = score.load_memories(write_manifest(tmp_path))
    rows = score.draft_call(CALL, memories)["rows"]
    first, second = rows
    assert (first["order_shown"], second["order_shown"]) == (1, 2)
    assert first["outcome"] == "unaided" and first["hint_level"] == 0
    assert first["resonance"] == "high"
    assert first["response_latency_ms"] is not None and first["response_latency_ms"] > 0
    assert second["outcome"] == "hinted" and second["hint_level"] == 1
    assert second["resonance"] == "low"
    assert all(r["scored_by"] == "rules" for r in rows)


def test_assign_follows_content_not_position(tmp_path):
    memories = score.load_memories(write_manifest(tmp_path))
    swapped = [{"robotics", "kasper", "gym"}, {"mirror", "lake", "robin", "picnic"}]
    assert score.assign(swapped, memories) == [1, 0]


def test_misspelled_names_still_match():
    assert score.heard("kasper", {"casper"})
    assert not score.heard("robin", {"rob"})


def test_split_segments_pads_to_n_when_anchors_are_missing():
    words = [{"t": float(t), "end": t + 0.5, "w": "word"} for t in range(100)]
    bounds = score.split_segments(words, 5)
    assert len(bounds) == 5 and bounds[0][0] == 0.0


def test_review_markdown_shows_each_memory(tmp_path):
    memories = score.load_memories(write_manifest(tmp_path))
    draft = score.draft_call(CALL, memories)
    md = score.review_markdown([draft], [CALL])
    assert md.count("### fu-a memory") == 2 and "Mirror Lake" in md


def test_work_dir_inside_repo_is_refused():
    with pytest.raises(followup.FollowupError):
        followup.check_outside_repo(followup.REPO / "data")
    real = followup.REPO / "data" / "raw" / "real" / "followup"
    assert followup.check_outside_repo(real, allow_real_data=True) == real.resolve()
    with pytest.raises(followup.FollowupError):
        followup.check_outside_repo(real)


def test_pilot_map_and_first_session_dates(tmp_path):
    parsed = tmp_path / "parsed.json"
    parsed.write_text(
        json.dumps({"fu-a": {"folder": "Sam 11-09-26"}, "fu-b": {"folder": "Alex 11-11-26"}})
    )
    assert followup.pilot_map(parsed) == {"sam": "fu-a", "alex": "fu-b"}
    assert followup.first_session_dates(parsed)["fu-b"] == "2026-11-11"
    parsed.write_text(json.dumps({"fu-a": {"folder": "Sam 1"}, "fu-b": {"folder": "sam 2"}}))
    with pytest.raises(followup.FollowupError):
        followup.pilot_map(parsed)


def review_row(**over):
    row = {
        "family_id": "fu-a",
        "memory_index": "1",
        "order_shown": "1",
        "segment_start_s": "60",
        "segment_end_s": "90",
        "hint_level": "0",
        "outcome": "unaided",
        "resonance": "high",
        "response_latency_ms": "2500",
        "facts_total": "4",
        "facts_recalled": "3",
        "new_details": "1",
        "new_detail_texts": "we swam",
        "links_to_other_memories": "0",
        "linked_memory_indexes": "",
        "saw_notes": "no",
        "scored_by": "rules",
        "confidence": "low",
        "confirmed": "yes",
        "reviewer_note": "",
    }
    return {**row, **over}


def test_attempt_timing_and_gap():
    a = loader.attempt_from_row(review_row(), CALL)
    assert a["session_started_at"] == dt.datetime(2026, 11, 30, 1, 58, tzinfo=dt.UTC)
    assert a["created_at"] == a["session_started_at"] + dt.timedelta(seconds=60)
    # first session: 2026-11-10 12:00 US Eastern = 17:00 UTC
    assert a["days_since_last_attempt"] == pytest.approx(
        (
            dt.datetime(2026, 11, 30, 1, 59, tzinfo=dt.UTC)
            - dt.datetime(2026, 11, 10, 17, tzinfo=dt.UTC)
        ).total_seconds()
        / 86400
    )
    assert a["external_ref"] == "fu-a:0" and a["facts_dropped"] == 1
    assert a["scored_by"] == "human" and a["new_detail_texts"] == ["we swam"]


@pytest.mark.parametrize(
    "over",
    [
        {"hint_level": "4"},
        {"outcome": "forgot"},
        {"resonance": "huge"},
        {"saw_notes": "maybe"},
        {"outcome": "unaided", "hint_level": "2"},
        {"outcome": "hinted", "hint_level": "0"},
    ],
)
def test_bad_review_values_are_refused(over):
    with pytest.raises(loader.ReviewError):
        loader.attempt_from_row(review_row(**over), CALL)


def test_unconfirmed_rows_need_an_explicit_dry_run():
    rows = [review_row(confirmed="")]
    with pytest.raises(loader.ReviewError):
        loader.attempts_from_review(rows, {"fu-a": CALL})
    assert (
        loader.attempts_from_review(rows, {"fu-a": CALL}, allow_unconfirmed=True)[0]["scored_by"]
        == "rules"
    )


def test_write_outputs_keeps_texts_out_of_the_parquet(tmp_path):
    import pyarrow.parquet as pq

    attempts = [loader.attempt_from_row(review_row(), CALL)]
    manifest = loader.write_outputs(attempts, tmp_path)
    table = pq.read_table(tmp_path / "attempts.parquet")
    assert "new_detail_texts" not in table.column_names and table.num_rows == 1
    assert manifest["scored_by"] == "human" and manifest["n_attempts"] == 1
    assert json.loads((tmp_path / "new_details.json").read_text()) == {"fu-a:0": ["we swam"]}


def test_cli_draft_and_load_round_trip(tmp_path, monkeypatch):
    work = tmp_path / "work"
    (work / "transcripts").mkdir(parents=True)
    (work / "transcripts" / "fu-a.json").write_text(json.dumps(CALL))
    monkeypatch.setattr(followup, "REPO", tmp_path / "repo")  # tmp_path is outside the repo
    real = tmp_path / "real"
    write_manifest(real)
    # draft globs pilot-*.json; name the synthetic transcript to match
    (work / "transcripts" / "fu-a.json").rename(work / "transcripts" / "pilot-fu.json")
    assert followup.main(["--work-dir", str(work), "draft", "--real-dir", str(real)]) == 0
    rows = list(csv.DictReader((work / "review.csv").open()))
    assert len(rows) == 2 and (work / "review.md").is_file()
    for r in rows:
        r["confirmed"] = "yes"
    with (work / "review.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=score.CSV_FIELDS)
        w.writeheader()
        w.writerows(rows)
    out = tmp_path / "out"
    assert followup.main(["--work-dir", str(work), "load", "--out-dir", str(out)]) == 0
    assert json.loads((out / "manifest.json").read_text())["n_attempts"] == 2


def test_llm_rows_follow_the_rubric():
    item = {
        "memory_index": 2,
        "order_shown": 1,
        "segment_start_s": 10.0,
        "segment_end_s": 30.0,
        "hints_given": 0,
        "outcome": "hinted",
        "resonance": None,
        "first_specific_fact_s": 12.5,
        "verified_facts": [{"fact": "gym", "recalled": True}, {"fact": "2024", "recalled": False}],
        "new_details": ["a; b"],
        "linked_memory_indexes": [2, 1],
        "rationale": "r",
        "confidence": "medium",
        "saw_notes": True,
    }
    row = followup_llm.to_row("fu-a", item, {"memory_index": 2})
    assert row["hint_level"] == 0 and row["confidence"] == "low"  # never invents a hint
    assert row["rationale"].startswith("CHECK") and row["response_latency_ms"] == 2500
    assert (row["facts_total"], row["facts_recalled"]) == (2, 1)
    assert row["linked_memory_indexes"] == "1" and row["new_detail_texts"] == "a, b"
    assert row["scored_by"] == "llm" and row["resonance"] == ""


def test_llm_pass_without_a_key_keeps_the_rules(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    drafts = [{"pilot_id": "fu-a", "rows": []}]
    assert followup_llm.llm_pass(drafts, [CALL], {"fu-a": []}, 3.0, True, tmp_path) == drafts


def test_llm_estimate_is_small_and_over_budget_stops(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    memories = {"fu-a": score.load_memories(write_manifest(tmp_path, allow=True))}
    assert 0 < followup_llm.estimate_usd([CALL], memories) < 0.1
    with pytest.raises(SystemExit):
        followup_llm.llm_pass(
            [{"pilot_id": "fu-a", "rows": []}], [CALL], memories, 0.0, True, tmp_path
        )


def test_llm_pass_skips_families_without_external_model_consent(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    sent = []
    monkeypatch.setattr(followup_llm, "request", lambda body, key: sent.append(body))
    memories = {"fu-a": score.load_memories(write_manifest(tmp_path))}
    assert not any(m["allow_external_models"] for m in memories["fu-a"])  # absent -> False
    drafts = [{"pilot_id": "fu-a", "rows": [{"memory_index": 1}]}]
    assert followup_llm.llm_pass(drafts, [CALL], memories, 3.0, True, tmp_path) == drafts
    assert sent == []


def test_llm_pass_uses_the_answer_and_word_timestamps(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    memories = {"fu-a": score.load_memories(write_manifest(tmp_path, allow=True))}
    item = {
        "order_shown": 1,
        "hints_given": 0,
        "outcome": "unaided",
        "resonance": "high",
        "first_specific_fact_s": None,
        "verified_facts": [{"fact": "lake", "recalled": True}],
        "new_details": ["we swam"],
        "linked_memory_indexes": [],
        "saw_notes": False,
        "rationale": "r",
        "confidence": "high",
    }
    answer = {
        "memories": [
            {**item, "memory_index": 1, "segment_start_s": 0.0, "segment_end_s": 40.0},
            {
                **item,
                "memory_index": 2,
                "order_shown": 2,
                "segment_start_s": 40.0,
                "segment_end_s": 70.0,
            },
        ]
    }
    response = {
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        "choices": [{"message": {"content": json.dumps(answer)}}],
    }
    monkeypatch.setattr(followup_llm, "request", lambda body, key: response)
    drafts = [score.draft_call(CALL, memories["fu-a"])]
    rows = followup_llm.llm_pass(drafts, [CALL], memories, 3.0, True, tmp_path)[0]["rows"]
    assert [r["scored_by"] for r in rows] == ["llm", "llm"]
    assert rows[0]["new_detail_texts"] == "we swam"
    # "Mirror" (third word of the 4.0 s line, 4.8 s) is the first fact word; "Okay" is at 0 s
    assert rows[0]["response_latency_ms"] == 4800
    assert (tmp_path / "llm_cost.jsonl").is_file()


# Database loading


def register(conn, family_id, photo):
    """Register a one-photo real family and give it a memory event, as the processor would."""
    from register import register_family

    run = db.execute_global(
        conn, "INSERT INTO pipeline_runs (data_version, git_commit) VALUES ('t','t') RETURNING id"
    )
    family = CollectedFamily(
        family_id=family_id,
        name=family_id,
        source="real",
        allow_external_models=False,
        people=[CollectedPerson(name="Sam", relationship="self", birth_year=2004, is_focal=True)],
        uploads=[
            CollectedUpload(
                photo_path=photo,
                audio_path=None,
                notes=FamilyNotes(
                    uploader_name="Sam", notes="picnic", external_ref=f"{family_id}:0"
                ),
            )
        ],
    )
    register_family(conn, family, str(run["id"]))
    media = db.fetch_one(
        conn, "SELECT id FROM media_items WHERE family_id = %(family_id)s", family_id=family_id
    )
    event = db.execute(
        conn,
        """INSERT INTO memory_events (family_id, title, summary)
                                VALUES (%(family_id)s, 't', 's') RETURNING id""",
        family_id=family_id,
    )
    db.execute_global(
        conn,
        "INSERT INTO event_media (event_id, media_item_id) VALUES (%(e)s, %(m)s)",
        e=event["id"],
        m=media["id"],
    )
    return event["id"]


@pytest.mark.integration
def test_load_to_db_writes_real_rows_once_and_only_for_that_family(settings, tmp_path):
    require_database(settings)
    reset_test_database(settings)
    photo_a, photo_b = tmp_path / "a.jpg", tmp_path / "b.jpg"
    photo_a.write_bytes(b"photo a")
    photo_b.write_bytes(b"photo b")
    attempts = [
        loader.attempt_from_row(review_row(), CALL),
        loader.attempt_from_row(review_row(memory_index="2"), CALL),  # no such event: skipped
    ]
    with db.connect(settings) as conn:
        event_a = register(conn, "fu-a", photo_a)
        register(conn, "fu-b", photo_b)
        counts = loader.load_to_db(conn, attempts)
        again = loader.load_to_db(conn, attempts)
        row = db.fetch_one(
            conn,
            """SELECT a.*, s.started_at, s.stop_reason FROM recall_attempts a
                                    JOIN sessions s ON s.id = a.session_id
                                    WHERE a.family_id = %(family_id)s""",
            family_id="fu-a",
        )
        other = db.fetch_all(
            conn, "SELECT id FROM recall_attempts WHERE family_id = %(family_id)s", family_id="fu-b"
        )
        facts = db.fetch_all(
            conn, "SELECT * FROM facts WHERE family_id = %(family_id)s", family_id="fu-a"
        )
    assert counts == {"sessions": 1, "attempts": 1, "facts": 1, "missing_events": 1}
    assert again == {"sessions": 0, "attempts": 0, "facts": 0, "missing_events": 1}
    assert row["event_id"] == event_a and row["stop_reason"] == "completed"
    assert row["created_at"] == attempts[0]["created_at"]
    assert row["started_at"] == attempts[0]["session_started_at"]
    assert other == []
    assert [(f["source"], f["verified"], f["field"]) for f in facts] == [
        ("transcript", False, "detail")
    ]
