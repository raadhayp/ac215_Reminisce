"""Pilot follow-up evaluation: aggregates only (no names, no quotes, no per-person rows).

Reads the scored follow-up attempts (attempts.parquet from `followup.py load`) and the pilot
manifests, and prints one JSON report with:

1. recall summary: unaided rate, mean hint level, resonance shares, median latency
2. model check: the production recall model's predicted p(unaided) for each real cue, built
   with the shared build_features, against the real outcome: calibration table, Brier score,
   log-loss (AUC only if both classes have at least 5 rows). n = 50 healthy adults: a sanity
   check, not an evaluation.
3. simulator check: the simulator's healthy_baseline profile, cued once after an 18-21 day
   gap (the real gaps), vs the real unaided rate
4. evolve / connect: verified facts recalled and dropped, new details, links to other memories

    uv run --project src/model-training --frozen python scripts/followup_eval.py \
        --attempts ~/reminisce-followup-review/out/attempts.parquet \
        --real-dir data/raw/real --out docs/examples/followup_eval.json

Ground truth is read only through the simulator's own loader (simulator.patient).
"""

import argparse
import json
import math
import statistics
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from reminisce_common.features import build_features, memory_infos_from_family

REPO = Path(__file__).resolve().parents[1]

GAP_DAYS = (18, 19, 20, 21)
SIM_SEEDS = range(5)


def family_dict(manifest: dict) -> dict:
    """A pilot manifest in the dataset family.json shape memory_infos_from_family reads.

    Only the family-supplied fields the graph stores as verified facts are used. Memory keys
    are the manifests' external refs (`pilot-XX:<item index>`), as in the parquet.
    """
    focal = manifest["focal_person"]
    people = [
        {
            "name": focal["name"],
            "relationship": "self",
            "is_focal": True,
            "birth_year": focal.get("birth_year"),
        }
    ]
    people += [
        {"name": p["name"], "relationship": p["relationship"]} for p in manifest.get("people", [])
    ]
    memories = [
        {
            "memory_key": f"{manifest['family_id']}:{i}",
            "uploads": [
                {
                    "approx_date": item.get("approx_date"),
                    "place": item.get("place"),
                    "people_mentioned": item.get("people_mentioned", []),
                    "emotional_weight": item.get("emotional_weight"),
                    "voice_note": bool(item.get("voice_note_file")),
                }
            ],
        }
        for i, item in enumerate(manifest["items"])
    ]
    return {"family_id": manifest["family_id"], "people": people, "memories": memories}


def predicted_p(attempts: pd.DataFrame, real_dir: Path, model_dir: Path) -> np.ndarray:
    """The production model's p(unaided) for each attempt, from build_features.

    Each cue is the memory's first cue in the app, so the history is empty (as the serving
    path would see it). The release model does not use the gap feature, so the real 18-21
    day gap does not change its prediction; the gap is still reported.
    """
    from trainer.models.base import load_model

    model = load_model(model_dir)
    infos = {}
    for fid in attempts["family_id"].unique():
        manifest = yaml.safe_load((real_dir / fid / "manifest.yaml").read_text())
        infos.update({m.memory_id: m for m in memory_infos_from_family(family_dict(manifest))})
    rows = [
        build_features(infos[ref], [], now_day=0.0, ref_year=at.year)
        for ref, at in zip(attempts["external_ref"], attempts["created_at"], strict=True)
    ]
    return model.predict_proba(pd.DataFrame(rows))


def calibration(p: np.ndarray, y: np.ndarray, bins: int = 5) -> list[dict]:
    """Equal-width probability bins: mean predicted p vs observed unaided rate."""
    edges = np.linspace(0, 1, bins + 1)
    table = []
    for lo, hi in zip(edges[:-1], edges[1:], strict=True):
        mask = (p >= lo) & ((p < hi) if hi < 1 else (p <= hi))
        if mask.any():
            table.append(
                {
                    "bin": f"{lo:.1f}-{hi:.1f}",
                    "n": int(mask.sum()),
                    "mean_p": round(float(p[mask].mean()), 3),
                    "observed": round(float(y[mask].mean()), 3),
                }
            )
    return table


def model_check(p: np.ndarray, y: np.ndarray) -> dict:
    """Brier, log-loss, calibration; AUC only with at least 5 rows in each class."""
    eps = 1e-6
    q = np.clip(p, eps, 1 - eps)
    out = {
        "n": int(len(y)),
        "observed_unaided_rate": round(float(y.mean()), 3),
        "mean_predicted_p": round(float(p.mean()), 3),
        "brier": round(float(np.mean((p - y) ** 2)), 4),
        "log_loss": round(float(-np.mean(y * np.log(q) + (1 - y) * np.log(1 - q))), 4),
        "brier_of_constant_base_rate": round(float(y.mean() * (1 - y.mean())), 4),
        "calibration": calibration(p, y),
    }
    if min(y.sum(), len(y) - y.sum()) >= 5:
        from sklearn.metrics import roc_auc_score

        out["auc"] = round(float(roc_auc_score(y, p)), 3)
    else:
        out["auc"] = "not computed: fewer than 5 rows in one class"
    return out


def simulator_check(synthetic_dir: Path, truth_dir: Path, generated: list[str]) -> dict:
    """Simulated healthy_baseline people, each memory cued once after an 18-21 day gap.

    Uses the simulator's own code: the memory starts at its initial stability, last reviewed
    `gap` days earlier, with that day's noise; one cue with the hint ladder. Reports the
    unaided share overall and for memories from the last 10 years (the pilot's are recent).
    """
    from simulator import recall
    from simulator.patient import load_patients
    from simulator.simulate import _run_cue, day_noise

    patients = [
        p
        for p in load_patients(synthetic_dir, truth_dir, generated)
        if p.profile == "healthy_baseline"
    ]
    outcomes, recent = [], []
    for patient in patients:
        for m in patient.memories:
            for seed in SIM_SEEDS:
                for gap in GAP_DAYS:
                    state = {
                        "stability": recall.initial_stability(
                            patient.baseline_strength[m.memory_id]
                        ),
                        "last_review": -float(gap),
                    }
                    row = _run_cue(
                        patient,
                        state,
                        m.memory_id,
                        m.year,
                        m.emotional_weight,
                        0,
                        0.0,
                        day_noise(patient, seed, gap),
                        seed,
                        gap,
                    )
                    outcomes.append(row["outcome"] == "unaided")
                    if m.life_period == "recent":
                        recent.append(row["outcome"] == "unaided")
    return {
        "healthy_baseline_families": len(patients),
        "cues": len(outcomes),
        "simulated_unaided_rate": round(statistics.fmean(outcomes), 3) if outcomes else None,
        "simulated_unaided_rate_recent_memories": round(statistics.fmean(recent), 3)
        if recent
        else None,
        "recent_cues": len(recent),
    }


def summary(df: pd.DataFrame) -> dict:
    """Unaided rate, hint level, resonance shares, latency, gap: pooled over all cues."""
    res = df["resonance"].fillna("not asked").value_counts(normalize=True)
    lat = df["response_latency_ms"].dropna()
    return {
        "n_attempts": int(len(df)),
        "n_participants": int(df["family_id"].nunique()),
        "outcome_shares": {
            k: round(float(v), 3) for k, v in df["outcome"].value_counts(normalize=True).items()
        },
        "unaided_rate": round(float((df["outcome"] == "unaided").mean()), 3),
        "mean_hint_level": round(float(df["hint_level"].mean()), 2),
        "resonance_shares": {k: round(float(v), 3) for k, v in res.items()},
        "latency_median_ms": int(lat.median()) if len(lat) else None,
        "latency_n": int(len(lat)),
        "gap_days_min": round(float(df["days_since_last_attempt"].min()), 1),
        "gap_days_max": round(float(df["days_since_last_attempt"].max()), 1),
        "saw_notes_share": round(float(df["saw_notes"].mean()), 3),
        "scored_by": sorted(df["scored_by"].unique().tolist()),
    }


def evolve_connect(df: pd.DataFrame) -> dict:
    """Per-memory detail metrics, as distributions over the memories (no per-person rows)."""
    share = df["facts_recalled"] / df["facts_total"].where(df["facts_total"] > 0)

    def dist(s: pd.Series) -> dict:
        s = s.dropna()
        return {
            "mean": round(float(s.mean()), 2),
            "median": round(float(s.median()), 2),
            "min": round(float(s.min()), 2),
            "max": round(float(s.max()), 2),
        }

    return {
        "verified_facts_per_memory": dist(df["facts_total"]),
        "verified_facts_recalled": dist(df["facts_recalled"]),
        "verified_facts_dropped": dist(df["facts_dropped"]),
        "share_of_verified_facts_recalled": dist(share),
        "memories_with_a_dropped_fact": round(float((df["facts_dropped"] > 0).mean()), 3),
        "new_details_per_memory": dist(df["new_details"]),
        "memories_with_a_new_detail": round(float((df["new_details"] > 0).mean()), 3),
        "memories_linked_to_another": round(float((df["links_to_other_memories"] > 0).mean()), 3),
        "links_per_memory": dist(df["links_to_other_memories"]),
        "by_order_shown": {
            int(k): {
                "unaided_rate": round(float((g["outcome"] == "unaided").mean()), 3),
                "share_recalled": round(float(share[g.index].mean()), 3),
            }
            for k, g in df.groupby("order_shown")
        },
    }


def main(argv: list[str] | None = None) -> int:
    """Compute every section and write the JSON report (stdout and --out)."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--attempts", type=Path, required=True)
    ap.add_argument("--real-dir", type=Path, default=REPO / "data" / "raw" / "real")
    ap.add_argument("--model-dir", type=Path, default=REPO / "models" / "release" / "recall")
    ap.add_argument("--synthetic-dir", type=Path, default=REPO / "data" / "synthetic")
    ap.add_argument("--truth-dir", type=Path, default=REPO / "data" / "ground_truth")
    ap.add_argument("--generated", default="v2", help="comma-separated generated datasets")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)

    df = pd.read_parquet(args.attempts)
    y = (df["outcome"] == "unaided").astype(float).to_numpy()
    p = predicted_p(df, args.real_dir, args.model_dir)
    meta = json.loads((args.model_dir / "meta.json").read_text())
    # Cues where the person could read their own notes are not clean unaided recall.
    clean = ~df["saw_notes"].to_numpy(dtype=bool)
    report = {
        "summary": summary(df),
        "summary_notes_not_seen": summary(df[clean]) if clean.any() else None,
        "model_check": {"model_version": meta.get("model_version"), **model_check(p, y)},
        "model_check_notes_not_seen": model_check(p[clean], y[clean]) if clean.any() else None,
        "simulator_check": simulator_check(
            args.synthetic_dir, args.truth_dir, [g for g in args.generated.split(",") if g]
        ),
        "evolve_connect": evolve_connect(df),
    }
    text = json.dumps(
        report, indent=2, default=lambda v: None if isinstance(v, float) and math.isnan(v) else v
    )
    print(text)
    if args.out:
        args.out.write_text(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
