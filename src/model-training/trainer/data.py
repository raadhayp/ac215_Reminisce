"""From a simulated dataset to model-ready rows: featurize, label, split by family.

One row per cue that started at hint level 0, because only those cues tell us whether the
person could recall unaided (y = 1 if the outcome was `unaided`). Features come from
reminisce_common.features.build_features, the same function the API uses at serving time,
with only the history before that cue.

Splits are by family (held-out people), never by row: a person's cues are all in train, all
in validation or all in test. Within each forgetting rule, families are sorted by a hash of
their id and cut 60/20/20, so every split has every rule and the same family set always gets
the same assignment. Adding families moves the cut points, so a family can change split
between data versions (v2 -> v2+v3 moved 8 of the 33 shared families). Fixed hash thresholds
per split would keep it stable; that is planned for M5.
"""

import hashlib
import json
from collections import defaultdict

import pandas as pd

from reminisce_common.features import ALL_FEATURES, REF_DATE, Attempt, MemoryInfo, build_features
from trainer import io

SPLITS = (("train", 0.6), ("val", 0.2), ("test", 0.2))
EXTRA = ("delta_days", "log_delta_days")


def load_dataset(path: str) -> dict:
    """Read a simulator output directory (local or gs://)."""
    return {
        "attempts": io.read_parquet(path, "attempts.parquet"),
        "memories": io.read_parquet(path, "memories.parquet"),
        "families": io.read_parquet(path, "families.parquet"),
        "manifest": json.loads(io.read_text(path, "manifest.json")),
    }


def _memory_infos(memories: pd.DataFrame) -> dict[tuple[str, str], MemoryInfo]:
    """(family_id, memory_id) -> MemoryInfo, rebuilt from memories.parquet."""
    out = {}
    for r in memories.to_dict("records"):
        out[(r["family_id"], r["memory_id"])] = MemoryInfo(
            memory_id=r["memory_id"],
            family_id=r["family_id"],
            year=None if pd.isna(r["year"]) else int(r["year"]),
            life_period=r["life_period"],
            emotional_weight=None if pd.isna(r["emotional_weight"]) else int(r["emotional_weight"]),
            verified_fact_count=int(r["verified_fact_count"]),
            has_conflict=bool(r["has_conflict"]),
            n_people=int(r["n_people"]),
            has_voice_note=bool(r["has_voice_note"]),
            connectivity=int(r["connectivity"]),
        )
    return out


def featurize(dataset: dict) -> pd.DataFrame:
    """Feature rows for every hint-0 cue, each using only the history before it."""
    infos = _memory_infos(dataset["memories"])
    attempts = dataset["attempts"].sort_values(["family_id", "policy", "seed", "day"])
    rows = []
    for (family, policy, seed), run in attempts.groupby(["family_id", "policy", "seed"], sort=True):
        history: dict[str, list[Attempt]] = defaultdict(list)
        for a in run.itertuples(index=False):
            if a.start_hint_level == 0:
                feats = build_features(
                    infos[(family, a.event_id)],
                    history[a.event_id],
                    a.day,
                    REF_DATE.year + int(a.day // 365),
                )
                rows.append(
                    {
                        "family_id": family,
                        "memory_id": a.event_id,
                        "policy": policy,
                        "seed": seed,
                        "day": a.day,
                        **{k: feats[k] for k in (*ALL_FEATURES, *EXTRA)},
                        "y": int(a.outcome == "unaided"),
                        "true_p": a.true_p,
                    }
                )
            history[a.event_id].append(Attempt(a.event_id, a.day, a.hint_level, a.outcome))
    df = pd.DataFrame(rows)
    return df.merge(dataset["families"], on="family_id", how="left")


def _bucket(family_id: str) -> float:
    """A stable number in [0, 1) from the family id."""
    return int(hashlib.sha256(family_id.encode()).hexdigest()[:8], 16) / 16**8


def assign_splits(families: pd.DataFrame) -> dict[str, str]:
    """family_id -> train/val/test: 60/20/20 within each forgetting rule, by hashed order."""
    out = {}
    for _, group in families.groupby("forgetting_rule"):
        ids = sorted(group["family_id"], key=_bucket)
        n = len(ids)
        n_val = max(1, round(n * SPLITS[1][1]))
        n_test = max(1, round(n * SPLITS[2][1]))
        n_train = n - n_val - n_test
        for i, fid in enumerate(ids):
            out[fid] = "train" if i < n_train else "val" if i < n_train + n_val else "test"
    return out


def with_splits(df: pd.DataFrame, families: pd.DataFrame) -> pd.DataFrame:
    """Add a `split` column (by family)."""
    return df.assign(split=df["family_id"].map(assign_splits(families)))
