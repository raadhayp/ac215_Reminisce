"""scripts/followup_eval.py on a synthetic follow-up (made-up family, seed simulator data)."""

import datetime as dt
import importlib.util
import json
from pathlib import Path

import pandas as pd
import yaml

REPO = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("followup_eval", REPO / "scripts/followup_eval.py")
followup_eval = importlib.util.module_from_spec(spec)
spec.loader.exec_module(followup_eval)


def test_report_on_a_synthetic_followup(tmp_path):
    items = [
        {
            "notes": f"memory {i}",
            "approx_date": "2025-07",
            "place": "Lake",
            "people_mentioned": ["Robin"],
            "voice_note_file": "media/v.m4a",
        }
        for i in range(6)
    ]
    (tmp_path / "real" / "fu-a").mkdir(parents=True)
    (tmp_path / "real" / "fu-a" / "manifest.yaml").write_text(
        yaml.safe_dump(
            {
                "family_id": "fu-a",
                "focal_person": {"name": "Sam", "birth_year": 2004},
                "people": [],
                "items": items,
            }
        )
    )
    outcomes = ["unaided"] * 5 + ["hinted"]
    at = dt.datetime(2026, 11, 30, tzinfo=dt.UTC)
    pd.DataFrame(
        {
            "family_id": "fu-a",
            "external_ref": [f"fu-a:{i}" for i in range(6)],
            "order_shown": range(1, 7),
            "created_at": at,
            "outcome": outcomes,
            "hint_level": [0] * 5 + [1],
            "resonance": [None] * 6,
            "response_latency_ms": [1000, 2000, 3000, None, 4000, 5000],
            "days_since_last_attempt": 19.5,
            "facts_total": 4,
            "facts_recalled": [4, 3, 3, 2, 4, 1],
            "facts_dropped": [0, 1, 1, 2, 0, 3],
            "new_details": [0, 1, 2, 0, 0, 1],
            "links_to_other_memories": [0, 0, 1, 0, 0, 0],
            "saw_notes": [False] * 5 + [True],
            "scored_by": "human",
        }
    ).to_parquet(tmp_path / "attempts.parquet")
    out = tmp_path / "report.json"
    assert (
        followup_eval.main(
            [
                "--attempts",
                str(tmp_path / "attempts.parquet"),
                "--real-dir",
                str(tmp_path / "real"),
                "--generated",
                "",
                "--out",
                str(out),
            ]
        )
        == 0
    )
    report = json.loads(out.read_text())
    assert report["summary"]["unaided_rate"] == round(5 / 6, 3)
    assert report["summary"]["latency_median_ms"] == 3000
    check = report["model_check"]
    assert check["n"] == 6 and 0 <= check["brier"] <= 1
    assert check["auc"].startswith("not computed")  # only one hinted row
    assert sum(b["n"] for b in check["calibration"]) == 6
    assert report["simulator_check"]["healthy_baseline_families"] == 1
    assert 0 <= report["simulator_check"]["simulated_unaided_rate"] <= 1
    assert report["summary_notes_not_seen"]["n_attempts"] == 5
    assert report["evolve_connect"]["memories_with_a_new_detail"] == 0.5
