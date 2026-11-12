"""The adaptive cue policy, shared by the evaluator (simulated sessions) and the API.

Given each memory's predicted probability of unaided recall right now (`p`, from the recall
model), it picks the next memory and the hint level to start at:

1. Coverage first: a memory not cued in the last COVERAGE_WINDOW - 1 sessions (or never cued)
   is overdue and must be cued now, so every memory is cued at least once every
   COVERAGE_WINDOW sessions. A policy cannot win by cueing only the easy memories.
2. Otherwise, desirable difficulty: the memory whose p is closest to TARGET_P (0.6), hard
   enough that recalling it strengthens it, easy enough that it usually succeeds.
3. Start hint level from p: >= 0.7 -> 0, 0.5-0.7 -> 1, 0.3-0.5 -> 2, < 0.3 -> 3.

Ties are broken by memory id, so the same inputs always give the same choice.

The fixed-hint baseline's memory order (round_robin_order) lives here too, so the API's
baseline session and the simulator's BaselinePolicy use the same rule.
"""

import hashlib
from dataclasses import dataclass

TARGET_P = 0.6
COVERAGE_WINDOW = 5  # every memory at least once every 5 sessions (docs/evaluation_plan.md)
# (lower bound of p, start level), checked in order.
START_LEVELS = ((0.7, 0), (0.5, 1), (0.3, 2))


@dataclass(frozen=True)
class Candidate:
    """One memory the policy may cue next."""

    memory_id: str
    p: float  # predicted probability of unaided recall now
    sessions_since_cued: int | None  # sessions since it was last cued; None if never


def start_hint_level(p: float) -> int:
    """Hint level to start at for a memory with predicted unaided-recall probability p."""
    for lower, level in START_LEVELS:
        if p >= lower:
            return level
    return 3


def is_overdue(candidate: Candidate, window: int = COVERAGE_WINDOW) -> bool:
    """True if skipping it this session could break the coverage rule."""
    since = candidate.sessions_since_cued
    return since is None or since >= window - 1


def choose_next(
    candidates: list[Candidate],
    cued_this_session: set[str] = frozenset(),
    target: float = TARGET_P,
    window: int = COVERAGE_WINDOW,
) -> tuple[Candidate, int] | None:
    """The next memory and its start hint level, or None if every memory was cued already."""
    pool = [c for c in candidates if c.memory_id not in cued_this_session]
    if not pool:
        return None
    overdue = [c for c in pool if is_overdue(c, window)]
    if overdue:
        # Most overdue first (never cued counts as most overdue), then desirable difficulty.
        def key(c: Candidate):
            since = c.sessions_since_cued
            return (-(since if since is not None else 10**6), abs(c.p - target), c.memory_id)

        best = min(overdue, key=key)
    else:
        best = min(pool, key=lambda c: (abs(c.p - target), c.memory_id))
    return best, start_hint_level(best.p)


def round_robin_order(memory_ids: list[str], seed: int, family_id: str) -> list[str]:
    """A fixed, seeded shuffle of a family's memories (same seed -> same order)."""

    def key(memory_id: str) -> str:
        return hashlib.sha256(f"{seed}:{family_id}:{memory_id}".encode()).hexdigest()

    return sorted(memory_ids, key=key)
