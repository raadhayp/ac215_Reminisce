"""Evaluation framework: score one session, and score policies and models overall.

Scoring one session (a report card; components reported separately):
- recall credit per cue: unaided 1.0, recalled at hint 1 = 0.67, hint 2 = 0.33, hint 3 = 0.1,
  missed or incorrect 0. Session recall score = mean credit.
- hint cost: mean hint level needed (missed or incorrect = 4).
- resonance: share of high / medium / low.
- effort: median response latency.
- coverage: every memory cued at least once in the last 5 sessions (checked once 5 sessions
  exist).
- composite (proposed weights): 0.6 x recall + 0.2 x high-resonance share
  + 0.2 x (1 - hint cost / 4); zero if coverage is violated.

Scoring overall:
- model quality: AUC, log-loss, ECE and a reliability curve on held-out families.
- policy quality: adaptive (pre-registered, start hint from p), adaptive_select (selection
  only, the API default), the fixed-hint baseline and random, on the same simulated people
  and seeds, as paired differences with bootstrap 95% CIs, by forgetting rule and profile.
- trajectory: session score over sessions, per profile.

This module and the session simulator are the only code that read ground truth (through
simulator.patient), and only to run simulated people.
"""

from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd

from reminisce_common.features import LIFE_PERIODS
from reminisce_common.policy import COVERAGE_WINDOW
from simulator.patient import Patient
from simulator.policies import AdaptivePolicy, BaselinePolicy, RandomPolicy
from simulator.simulate import simulate

CREDIT = {0: 1.0, 1: 0.67, 2: 0.33, 3: 0.1}
WEIGHTS = {
    "proposed": (0.6, 0.2, 0.2),
    "recall_light": (0.4, 0.3, 0.3),
    "recall_heavy": (0.8, 0.1, 0.1),
}


def cue_credit(outcome: str, hint_level: int) -> float:
    """Recall credit for one cue."""
    return CREDIT[hint_level] if outcome in ("unaided", "hinted") else 0.0


def hint_needed(outcome: str, hint_level: int) -> int:
    """Hint level the person needed; 4 if they never recalled it (or recalled it wrongly)."""
    return hint_level if outcome in ("unaided", "hinted") else 4


def composite(
    recall: float,
    high_share: float,
    hint_cost: float,
    coverage_ok: bool,
    weights: tuple[float, float, float] = WEIGHTS["proposed"],
) -> float:
    """The weighted summary score, zero if the session broke the coverage rule."""
    if not coverage_ok:
        return 0.0
    w_recall, w_res, w_hint = weights
    return w_recall * recall + w_res * high_share + w_hint * (1 - hint_cost / 4)


def session_report(cues: pd.DataFrame, coverage_ok: bool) -> dict:
    """The report card for one session (cues = its recall_attempts rows)."""
    credit = [cue_credit(o, h) for o, h in zip(cues["outcome"], cues["hint_level"], strict=True)]
    needed = [hint_needed(o, h) for o, h in zip(cues["outcome"], cues["hint_level"], strict=True)]
    res = cues["resonance"].value_counts(normalize=True)
    card = {
        "cues": len(cues),
        "recall_score": float(np.mean(credit)),
        "hint_cost": float(np.mean(needed)),
        "unaided_rate": float((cues["outcome"] == "unaided").mean()),
        "resonance_high": float(res.get("high", 0.0)),
        "resonance_medium": float(res.get("medium", 0.0)),
        "resonance_low": float(res.get("low", 0.0)),
        "median_latency_ms": float(cues["response_latency_ms"].median()),
        # Not in the composite: failed attempts before the cue ended (start level to end level).
        "failed_attempts": float((cues["hint_level"] - cues["start_hint_level"]).mean())
        if "start_hint_level" in cues
        else float("nan"),
        "coverage_ok": bool(coverage_ok),
    }
    for name, w in WEIGHTS.items():
        card[f"composite_{name}"] = composite(
            card["recall_score"], card["resonance_high"], card["hint_cost"], coverage_ok, w
        )
    card["composite"] = card["composite_proposed"]
    return card


def coverage_by_session(
    attempts: pd.DataFrame, memory_ids: list[str], n_sessions: int, window: int = COVERAGE_WINDOW
) -> list[bool]:
    """For each session index: was every memory cued within the last `window` sessions?"""
    cued = attempts.groupby("session_index")["event_id"].agg(set).to_dict()
    out = []
    for i in range(n_sessions):
        if i < window - 1:
            out.append(True)  # the first window is not complete yet
            continue
        seen = set().union(*(cued.get(j, set()) for j in range(i - window + 1, i + 1)))
        out.append(set(memory_ids) <= seen)
    return out


def score_run(patient: Patient, attempts: list[dict], n_sessions: int) -> pd.DataFrame:
    """Report cards for every session of one simulated run."""
    df = pd.DataFrame(attempts)
    ok = coverage_by_session(df, [m.memory_id for m in patient.memories], n_sessions)
    rows = []
    for i, cues in df.groupby("session_index"):
        rows.append({"session_index": int(i), **session_report(cues, ok[int(i)])})
    return pd.DataFrame(rows)


def bootstrap_ci(
    diffs: np.ndarray, n_boot: int = 2000, seed: int = 0
) -> tuple[float, float, float]:
    """Mean of paired differences and its percentile bootstrap 95% CI."""
    diffs = np.asarray(diffs, float)
    rng = np.random.default_rng(seed)
    means = rng.choice(diffs, size=(n_boot, len(diffs)), replace=True).mean(axis=1)
    return float(diffs.mean()), float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


Predictor = Callable[[list[dict]], list[float]]


def compare_policies(
    patients: list[Patient],
    predict: Predictor,
    seeds: list[int],
    n_sessions: int,
    profiles: dict[str, tuple[str, str]],
) -> pd.DataFrame:
    """Report cards for baseline, random, adaptive and adaptive_select on the same people and seeds.

    `profiles` maps family_id -> (forgetting rule, profile) for the breakdowns.
    """
    policies = {
        "baseline": BaselinePolicy,
        "random": RandomPolicy,
        "adaptive": lambda: AdaptivePolicy(predict),
        "adaptive_select": lambda: AdaptivePolicy(predict, start_levels=False),
    }
    frames = []
    for patient in patients:
        for seed in seeds:
            for name, make in policies.items():
                _, attempts = simulate(patient, make(), n_sessions, seed)
                cards = score_run(patient, attempts, n_sessions)
                rule, profile = profiles[patient.family_id]
                frames.append(
                    cards.assign(
                        policy=name,
                        family_id=patient.family_id,
                        seed=seed,
                        forgetting_rule=rule,
                        profile=profile,
                    )
                )
    return pd.concat(frames, ignore_index=True)


METRICS = (
    "composite",
    "recall_score",
    "unaided_rate",
    "hint_cost",
    "resonance_high",
    "median_latency_ms",
    "failed_attempts",
)


def paired_differences(cards: pd.DataFrame, a: str, b: str, by: str | None = None) -> pd.DataFrame:
    """Policy a minus policy b, per (family, seed) unit, with bootstrap CIs; optionally by group."""
    units = (
        cards.groupby(["policy", "family_id", "seed", "forgetting_rule", "profile"])[list(METRICS)]
        .mean()
        .reset_index()
    )
    wide = units.pivot_table(
        index=["family_id", "seed", "forgetting_rule", "profile"],
        columns="policy",
        values=list(METRICS),
    ).reset_index()
    groups = [("all", wide)] if by is None else list(wide.groupby(by))
    rows = []
    for label, g in groups:
        for metric in METRICS:
            mean, lo, hi = bootstrap_ci((g[(metric, a)] - g[(metric, b)]).to_numpy())
            rows.append(
                {
                    "group": label if isinstance(label, str) else label[0],
                    "comparison": f"{a} - {b}",
                    "metric": metric,
                    "diff": mean,
                    "ci_low": lo,
                    "ci_high": hi,
                    "units": len(g),
                }
            )
    return pd.DataFrame(rows)


def sensitivity(cards: pd.DataFrame, a: str = "adaptive", b: str = "baseline") -> pd.DataFrame:
    """Does the a-vs-b conclusion flip under the alternative composite weightings?"""
    rows = []
    for name in WEIGHTS:
        tmp = cards.assign(composite=cards[f"composite_{name}"])
        d = paired_differences(tmp, a, b)
        r = d[d.metric == "composite"].iloc[0]
        rows.append(
            {
                "weights": name,
                "w_recall_res_hint": WEIGHTS[name],
                "diff": r["diff"],
                "ci_low": r["ci_low"],
                "ci_high": r["ci_high"],
                "verdict": _verdict(r["ci_low"], r["ci_high"], a, b),
            }
        )
    return pd.DataFrame(rows)


def _verdict(lo: float, hi: float, a: str, b: str) -> str:
    if lo > 0:
        return f"{a} better"
    if hi < 0:
        return f"{b} better"
    return "no clear difference"


def trajectory_figure(cards: pd.DataFrame, path: Path) -> Path:
    """Mean session composite over sessions, one panel per profile, one line per policy."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    profiles = sorted(cards["profile"].unique())
    fig, axes = plt.subplots(1, len(profiles), figsize=(4 * len(profiles), 3.2), sharey=True)
    axes = np.atleast_1d(axes)
    colors = {
        "baseline": "#7a7a7a",
        "random": "#c98b2b",
        "adaptive": "#3b6ea5",
        "adaptive_select": "#5a9e6f",
    }
    for ax, prof in zip(axes, profiles, strict=True):
        sub = cards[cards.profile == prof]
        for pol, g in sub.groupby("policy"):
            m = g.groupby("session_index")["composite"].mean()
            ax.plot(m.index, m.values, label=pol, color=colors.get(pol), lw=1.5)
        ax.set(title=prof.replace("_", " "), xlabel="session")
    axes[0].set_ylabel("session composite score")
    axes[0].legend(frameon=False, fontsize=8)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return path


MIN_CUES_PER_MEMORY = 10  # per-memory calibration needs enough cues to mean anything


def _period(rows: pd.DataFrame) -> pd.Series:
    """The life period back from the lp_* one-hot features ('unknown' for undated memories)."""
    cols = [f"lp_{p}" for p in LIFE_PERIODS]
    found = rows[cols].idxmax(axis=1).str.removeprefix("lp_")
    return found.where(rows[cols].sum(axis=1) > 0, "unknown")


def _group_table(df: pd.DataFrame, by: str) -> list[dict]:
    """Observed vs predicted unaided rate per group, with the gap."""
    out = []
    for value, g in df.groupby(by, sort=True):
        out.append(
            {
                by: value if isinstance(value, str) else int(value),
                "cues": len(g),
                "memories": int(g[["family_id", "memory_id"]].drop_duplicates().shape[0]),
                "observed": float(g["y"].mean()),
                "predicted": float(g["p"].mean()),
                "gap": float(g["p"].mean() - g["y"].mean()),
            }
        )
    return out


def per_memory_report(rows: pd.DataFrame, p: np.ndarray) -> dict:
    """Per-memory evaluation of a recall model on held-out cues (M1 feedback).

    `rows` are feature rows (family_id, memory_id, policy, seed, day, y, lp_*,
    emotional_weight); `p` the model's predicted unaided-recall probability for each.

    - trajectory: for each memory in each simulated run, the unaided rate over its first
      third of cues vs its last third, observed and predicted; summarized by the share of
      memories that improve or decline, and how well predicted changes track observed ones.
    - calibration: for each memory (all runs pooled, at least MIN_CUES_PER_MEMORY cues),
      |mean predicted - observed unaided rate|; summarized by median, 90th percentile and
      the share within 0.10.
    - by life period and by emotional weight: observed vs predicted unaided rate per group.
    """
    df = rows.assign(
        p=np.asarray(p, float),
        life_period=_period(rows),
        weight=(rows["emotional_weight"] * 2 + 3).round().astype(int),
    )
    changes = []
    for _, g in df.sort_values("day").groupby(["family_id", "memory_id", "policy", "seed"]):
        third = len(g) // 3
        if third < 1:
            continue
        first, last = g.iloc[:third], g.iloc[-third:]
        changes.append((last["y"].mean() - first["y"].mean(), last["p"].mean() - first["p"].mean()))
    obs, pred = (np.array(c) for c in zip(*changes, strict=True)) if changes else ([], [])
    per_mem = df.groupby(["family_id", "memory_id"]).agg(
        cues=("y", "size"), observed=("y", "mean"), predicted=("p", "mean")
    )
    per_mem = per_mem[per_mem["cues"] >= MIN_CUES_PER_MEMORY]
    gaps = (per_mem["predicted"] - per_mem["observed"]).abs()
    return {
        "trajectory": {
            "memory_runs": len(changes),
            "share_improving": float(np.mean(np.asarray(obs) > 0.05)) if changes else None,
            "share_declining": float(np.mean(np.asarray(obs) < -0.05)) if changes else None,
            "mean_observed_change": float(np.mean(obs)) if changes else None,
            "mean_predicted_change": float(np.mean(pred)) if changes else None,
            "change_correlation": float(np.corrcoef(obs, pred)[0, 1])
            if len(changes) > 2 and np.std(obs) > 0 and np.std(pred) > 0
            else None,
            "change_mae": float(np.mean(np.abs(obs - pred))) if changes else None,
        },
        "calibration": {
            "memories": len(per_mem),
            "median_gap": float(gaps.median()) if len(gaps) else None,
            "p90_gap": float(gaps.quantile(0.9)) if len(gaps) else None,
            "share_within_0_10": float((gaps <= 0.10).mean()) if len(gaps) else None,
        },
        "by_life_period": _group_table(df, "life_period"),
        "by_emotional_weight": _group_table(df, "weight"),
    }


def predictor(model) -> Predictor:
    """Wrap a fitted recall model as the policy's predict(feature dicts) -> p list."""

    def predict(feats: list[dict]) -> list[float]:
        return model.predict_proba(pd.DataFrame(feats)).tolist()

    return predict
