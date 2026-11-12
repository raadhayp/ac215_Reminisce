"""Cue policies. Each picks the next memory and the hint level to start at.

All three run against the same simulated patients and seeds, which is what makes the policy
comparison fair:

- BaselinePolicy: the M2 fixed-hint baseline. A seeded round-robin over memories (the same
  order rule as the API's baseline), always starting at hint level 0.
- RandomPolicy: a random memory not yet cued this session, starting at hint level 0.
- AdaptivePolicy: the shared reminisce_common.policy, fed by a recall model's predictions.
  `adaptive` is the pre-registered policy (start hint from p); `adaptive_select`
  (start_levels=False) is selection only, the API default.
"""

import hashlib
import random
from collections.abc import Callable
from dataclasses import dataclass, field

from reminisce_common import policy as shared_policy
from reminisce_common.features import Attempt, MemoryInfo, build_features


@dataclass
class CueState:
    """Everything a policy may look at when choosing the next cue (no hidden truth)."""

    family_id: str
    memories: tuple[MemoryInfo, ...]
    history: list[Attempt]
    now_day: float
    ref_year: int
    session_index: int
    seed: int
    cued_this_session: set[str] = field(default_factory=set)
    last_cued_session: dict[str, int] = field(default_factory=dict)
    total_cues: int = 0


def round_robin_order(memory_ids: list[str], seed: int, family_id: str) -> list[str]:
    """Seeded fixed order: the same rule as api-service hints.round_robin_order."""

    def key(memory_id: str) -> str:
        return hashlib.sha256(f"{seed}:{family_id}:{memory_id}".encode()).hexdigest()

    return sorted(memory_ids, key=key)


class BaselinePolicy:
    """Fixed seeded round-robin, every cue starts at hint level 0."""

    name = "baseline"

    def __init__(self, order_seed: int = 42):
        self.order_seed = order_seed  # BASELINE_SEED in .env.example

    def next_cue(self, state: CueState) -> tuple[str, int] | None:
        """Next memory in the fixed order that was not cued in this session yet."""
        order = round_robin_order(
            [m.memory_id for m in state.memories], self.order_seed, state.family_id
        )
        for step in range(len(order)):
            memory_id = order[(state.total_cues + step) % len(order)]
            if memory_id not in state.cued_this_session:
                return memory_id, 0
        return None


class RandomPolicy:
    """Uniformly random memory not yet cued this session, hint level 0."""

    name = "random"

    def next_cue(self, state: CueState) -> tuple[str, int] | None:
        """A random uncued memory, from an RNG keyed by seed, family, session and position."""
        pool = sorted(
            m.memory_id for m in state.memories if m.memory_id not in state.cued_this_session
        )
        if not pool:
            return None
        rng = random.Random(
            f"random:{state.seed}:{state.family_id}:{state.session_index}:"
            f"{len(state.cued_this_session)}"
        )
        return rng.choice(pool), 0


Predictor = Callable[[list[dict[str, float]]], list[float]]


class AdaptivePolicy:
    """The shared adaptive policy with a recall model's predictions (p of unaided recall now)."""

    name = "adaptive"

    def __init__(self, predict: Predictor, start_levels: bool = True):
        self.predict = predict
        # start_levels=False is selection only, the API default (ADAPTIVE_START_LEVELS=zero):
        # the same memory choice, every cue starting at hint 0. True starts from p (=spec).
        self.start_levels = start_levels
        if not start_levels:
            self.name = "adaptive_select"

    def candidates(self, state: CueState) -> list[shared_policy.Candidate]:
        """Every memory with its predicted p and sessions since it was last cued."""
        feats = [
            build_features(m, state.history, state.now_day, state.ref_year) for m in state.memories
        ]
        ps = self.predict(feats)
        return [
            shared_policy.Candidate(
                m.memory_id,
                float(p),
                state.session_index - state.last_cued_session[m.memory_id]
                if m.memory_id in state.last_cued_session
                else None,
            )
            for m, p in zip(state.memories, ps, strict=True)
        ]

    def next_cue(self, state: CueState) -> tuple[str, int] | None:
        """Coverage first, then the memory closest to the target difficulty."""
        choice = shared_policy.choose_next(self.candidates(state), state.cued_this_session)
        if choice is None:
            return None
        candidate, level = choice
        return candidate.memory_id, level if self.start_levels else 0
