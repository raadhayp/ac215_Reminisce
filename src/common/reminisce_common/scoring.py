"""Per-session scoring shared by the evaluation framework (model-training) and the API.

The definitions are the evaluation plan's (docs/evaluation_plan.md):
- recall credit per cue: unaided 1.0, recalled at hint 1 = 0.67, hint 2 = 0.33, hint 3 = 0.1,
  missed or incorrect 0. Session recall score = mean credit.
- hint cost: mean hint level needed (missed or incorrect = 4).
- resonance: share of high / medium / low among the cues that were rated.
- coverage: every memory cued at least once in the last COVERAGE_WINDOW sessions.
- composite (proposed weights): 0.6 x recall + 0.2 x high-resonance share
  + 0.2 x (1 - hint cost / 4); zero if coverage is violated.

Plain Python (no pandas), so the API can score real sessions with the same numbers the
evaluator uses for simulated ones. trainer/evaluate.py imports the constants and the per-cue
functions from here; a model-training test pins session_card() equal to its session_report().
"""

from statistics import mean, median

from reminisce_common.policy import COVERAGE_WINDOW

CREDIT = {0: 1.0, 1: 0.67, 2: 0.33, 3: 0.1}
WEIGHTS = {
    "proposed": (0.6, 0.2, 0.2),
    "recall_light": (0.4, 0.3, 0.3),
    "recall_heavy": (0.8, 0.1, 0.1),
}


def cue_credit(outcome: str | None, hint_level: int) -> float:
    """Recall credit for one cue."""
    return CREDIT[hint_level] if outcome in ("unaided", "hinted") else 0.0


def hint_needed(outcome: str | None, hint_level: int) -> int:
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


def session_card(cues: list[dict], coverage_ok: bool) -> dict:
    """The report card for one session with at least one cue.

    `cues` are recall_attempts rows (outcome, hint_level, resonance, response_latency_ms).
    Resonance shares are over rated cues only (0.0 each if none was rated), as in the
    evaluator; the median latency is None when no latency was recorded.
    """
    credit = [cue_credit(c["outcome"], c["hint_level"]) for c in cues]
    needed = [hint_needed(c["outcome"], c["hint_level"]) for c in cues]
    rated = [c["resonance"] for c in cues if c.get("resonance")]
    latencies = [c["response_latency_ms"] for c in cues if c.get("response_latency_ms") is not None]
    card = {
        "cues": len(cues),
        "recall_score": float(mean(credit)),
        "hint_cost": float(mean(needed)),
        "mean_hint_level": float(mean(c["hint_level"] for c in cues)),
        "unaided_rate": float(mean(c["outcome"] == "unaided" for c in cues)),
        "resonance_rated": len(rated),
        **{
            f"resonance_{r}": rated.count(r) / len(rated) if rated else 0.0
            for r in ("high", "medium", "low")
        },
        "median_latency_ms": float(median(latencies)) if latencies else None,
        "coverage_ok": bool(coverage_ok),
    }
    card["composite"] = composite(
        card["recall_score"], card["resonance_high"], card["hint_cost"], coverage_ok
    )
    return card


def coverage(
    cued_by_session: list[set[str]], memory_ids: list[str], window: int = COVERAGE_WINDOW
) -> list[tuple[bool, float]]:
    """Per session: (coverage rule kept?, share of memories cued in the last `window` sessions).

    The rule is only checked once `window` sessions exist (the first window is not complete
    yet), exactly as the evaluator does; the share is reported from the first session on.
    """
    out = []
    for i in range(len(cued_by_session)):
        seen = set().union(*cued_by_session[max(0, i - window + 1) : i + 1])
        share = len(seen & set(memory_ids)) / len(memory_ids) if memory_ids else 1.0
        out.append((i < window - 1 or set(memory_ids) <= seen, share))
    return out
