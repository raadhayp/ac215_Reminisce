"""Run reminiscence sessions for one simulated patient under one policy.

    sessions, attempts = simulate(patient, policy, n_sessions, seed)

Session protocol (the same as the app): cue a memory at the policy's start level; if it is
not recalled, give the next hint, up to level 3. The cue ends `unaided` (recalled at level 0),
`hinted` (recalled at level 1-3), `incorrect` (a confident wrong answer, rare) or `missed`.

Fairness: random numbers come from streams keyed by (seed, family, ...), never from shared
state. The schedule (session days, cues per session) and each day's noise depend only on
(seed, family); a memory's outcome draws depend on (seed, family, session, memory). So two
policies run on the same patient and seed see the same days, the same good and bad days, and
the same luck for the same memory in the same session.

Output rows have exactly the `sessions` / `recall_attempts` columns, plus simulator extras
(`start_hint_level`, `day`, `policy`, `seed`) and `true_p`, the true probability of unaided
recall, which is for evaluation only and never a model feature.
"""

import datetime as dt
import math
import random

from reminisce_common.features import REF_DATE, Attempt
from simulator import recall
from simulator.patient import Patient
from simulator.policies import CueState

START = dt.datetime(REF_DATE.year, REF_DATE.month, REF_DATE.day, 10, tzinfo=dt.UTC)
INCORRECT_RATE = 0.1  # share of "recalls" that are confidently wrong, scaled by (1 - p)
CUES_PER_SESSION = (6, 8)
GAP_DAYS = (1, 10)


def _rng(*key) -> random.Random:
    """An independent random stream for one key (strings hash stably across runs)."""
    return random.Random(":".join(str(k) for k in key))


def schedule(family_id: str, n_sessions: int, seed: int) -> list[tuple[float, int]]:
    """(day, cues) for each session: gaps of 1-10 days, 6-8 cues; depends only on (seed, family)."""
    rng = _rng("schedule", seed, family_id)
    day, out = 0.0, []
    for _ in range(n_sessions):
        out.append((day, rng.randint(*CUES_PER_SESSION)))
        day += rng.randint(*GAP_DAYS)
    return out


def day_noise(patient: Patient, seed: int, day: float) -> float:
    """Shared logit offset for one day (good and bad days), scaled by the variability."""
    return _rng("day", seed, patient.family_id, int(day)).gauss(
        0.0, 4.0 * patient.day_to_day_variability
    )


def _resonance(
    rng: random.Random, weight: int | None, recalled: bool, level: int, failed: int
) -> str:
    """high / medium / low: more often high for emotional memories recalled easily, lower after
    each failed attempt (failing to retrieve is discouraging; the errorless-learning idea)."""
    score = 0.8 * ((weight or 3) - 3) / 2 + (0.6 * (1 - level / 3) if recalled else -0.8) - 0.2
    score += -0.35 * failed + rng.gauss(0.0, 0.5)
    return "high" if score > 0.5 else "low" if score < -0.5 else "medium"


def _latency_ms(rng: random.Random, p: float, failed_levels: int, recalled: bool) -> int:
    """Slower answers when recall is harder; each failed hint level adds time."""
    base = 1500 + 9000 * (1 - p) * math.exp(rng.gauss(0.0, 0.35))
    return int(base + 2500 * failed_levels + (6000 if not recalled else 0))


def simulate(patient: Patient, policy, n_sessions: int, seed: int) -> tuple[list[dict], list[dict]]:
    """Simulate n_sessions for one patient under one policy; returns (sessions, attempts)."""
    init = _rng("init", seed, patient.family_id)
    state = {}
    for m in sorted(patient.memories, key=lambda m: m.memory_id):
        b = patient.baseline_strength[m.memory_id]
        state[m.memory_id] = {
            "stability": recall.initial_stability(b) * math.exp(init.gauss(0.0, 0.2)),
            "last_review": -init.uniform(14.0, 180.0),  # last thought about before session 1
        }
    years = {m.memory_id: m.year for m in patient.memories}
    weights = {m.memory_id: m.emotional_weight for m in patient.memories}
    history: list[Attempt] = []
    last_cued: dict[str, int] = {}
    last_attempt_day: dict[str, float] = {}
    sessions, attempts = [], []
    total = 0
    for s_idx, (day, n_cues) in enumerate(schedule(patient.family_id, n_sessions, seed)):
        session_id = f"{patient.family_id}:{policy.name}:{seed}:{s_idx:03d}"
        noise = day_noise(patient, seed, day)
        sessions.append(
            {
                "id": session_id,
                "family_id": patient.family_id,
                "kind": policy.name,
                "started_at": START + dt.timedelta(days=day),
                "policy": policy.name,
                "seed": seed,
                "session_index": s_idx,
                "day": day,
            }
        )
        cued: set[str] = set()
        for c_idx in range(min(n_cues, len(patient.memories))):
            now = day + c_idx * 0.002  # cues a few minutes apart
            cue_state = CueState(
                family_id=patient.family_id,
                memories=patient.memories,
                history=history,
                now_day=now,
                ref_year=REF_DATE.year + int(now // 365),
                session_index=s_idx,
                seed=seed,
                cued_this_session=cued,
                last_cued_session=last_cued,
                total_cues=total,
            )
            choice = policy.next_cue(cue_state)
            if choice is None:
                break
            memory_id, start = choice
            row = _run_cue(
                patient,
                state[memory_id],
                memory_id,
                years[memory_id],
                weights[memory_id],
                start,
                now,
                noise,
                seed,
                s_idx,
            )
            prev = last_attempt_day.get(memory_id)
            attempts.append(
                {
                    "session_id": session_id,
                    "family_id": patient.family_id,
                    "event_id": memory_id,
                    **row,
                    "days_since_last_attempt": None if prev is None else now - prev,
                    "created_at": START + dt.timedelta(days=now),
                    "day": now,
                    "policy": policy.name,
                    "seed": seed,
                    "session_index": s_idx,
                    "cue_index": c_idx,
                }
            )
            history.append(Attempt(memory_id, now, row["hint_level"], row["outcome"]))
            cued.add(memory_id)
            last_cued[memory_id] = s_idx
            last_attempt_day[memory_id] = now
            total += 1
    return sessions, attempts


def _run_cue(patient, mem_state, memory_id, year, weight, start, now, noise, seed, s_idx) -> dict:
    """Escalate hints from `start` until recalled or missed; update the memory's stability."""
    rng = _rng("cue", seed, patient.family_id, s_idx, memory_id)
    age = (REF_DATE.year - year) if year is not None else 30.0
    r = recall.retention(
        patient.forgetting_rule, now - mem_state["last_review"], mem_state["stability"], age
    )
    strength = recall.effective_strength(
        patient.baseline_strength[memory_id],
        patient.forgetting_rule,
        patient.severity,
        patient.decline_rate_per_month,
        now / recall.DAYS_PER_MONTH,
        age,
    )
    p0 = recall.unaided_p(strength, r, noise)
    # One draw per cue: recalled at the first level whose probability beats it. Hints help
    # the same person on the same day, so outcomes across levels are not independent coin flips.
    u, wrong_draw = rng.random(), rng.random()
    outcome, level, p_level = "missed", 3, recall.hinted_p(p0, 3, patient.hint_benefit_per_level)
    for k in range(start, 4):
        p_k = recall.hinted_p(p0, k, patient.hint_benefit_per_level)
        if u < p_k:
            wrong = wrong_draw < INCORRECT_RATE * (1 - p_k)
            outcome = "incorrect" if wrong else ("unaided" if k == 0 else "hinted")
            level, p_level = k, p_k
            break
    recalled = outcome in ("unaided", "hinted")
    mem_state["stability"] = recall.updated_stability(
        mem_state["stability"], r, recalled, level, patient.severity
    )
    mem_state["last_review"] = now
    return {
        "hint_level": level,
        "start_hint_level": start,
        "outcome": outcome,
        "resonance": _resonance(rng, weight, recalled, level, level - start),
        "response_latency_ms": _latency_ms(rng, p_level, level - start, recalled),
        "true_p": p0,
    }
