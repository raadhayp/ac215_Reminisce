"""The simulated person's memory: how likely unaided recall is, and how a review changes it.

For memory m at time t (days):

    R      = retention(rule, delta, S)      delta = days since m was last reviewed, S = stability
    b_eff  = baseline_strength - decline_per_month * months * (1 + severity)
             (retrograde gradient only: minus 0.4 * severity * recency, recent memories weaker)
    p0     = b_eff * (FLOOR + (1 - FLOOR) * R)          long-held memories never drop to zero
    p0     = sigmoid(logit(p0) + day_noise)              good days and bad days
    p(k)   = min(0.99, p0 + k * hint_benefit)            each hint level helps

A successful recall at hint level k raises stability, more when retention was low (spacing):

    S <- S * (1 + GAIN * (1 - R) * (1 - k / 4) * (1 - 0.5 * severity))

A miss lowers it a little. This review effect is what lets a policy help: cueing a memory at
the right moment makes it stronger, cueing it too early wastes the cue.
"""

import math

FLOOR = 0.3  # share of baseline strength kept however long ago the last review was
GAIN = 3.0  # stability growth after a recall at near-zero retention
MISS_FACTOR = 0.85  # stability multiplier after a miss
MIN_STABILITY = 1.0  # days
DAYS_PER_MONTH = 30.4


def initial_stability(baseline_strength: float) -> float:
    """Days until retention falls to about 37% (exponential rule) before any session."""
    return 2.0 + 25.0 * baseline_strength**2


def recency(memory_age_years: float) -> float:
    """1 for a memory from this year, falling towards 0 for memories decades old."""
    return math.exp(-max(memory_age_years, 0.0) / 10.0)


def retention(rule: str, delta_days: float, stability: float, memory_age_years: float) -> float:
    """Share of the memory's strength still available after delta_days without review."""
    delta = max(delta_days, 0.0)
    if rule == "exponential":
        return math.exp(-delta / stability)
    if rule == "power_law":
        return 1.0 / (1.0 + delta / stability)
    if rule == "retrograde_gradient":
        # Recent memories are consolidated less, so they fade faster (Ribot's law).
        return math.exp(-delta / (stability * (0.3 + 0.7 * (1.0 - recency(memory_age_years)))))
    raise ValueError(f"unknown forgetting rule {rule!r}")


def effective_strength(
    baseline: float,
    rule: str,
    severity: float,
    decline_per_month: float,
    months: float,
    memory_age_years: float,
) -> float:
    """Baseline strength after slow decline (and, for the retrograde rule, recency loss)."""
    b = baseline - decline_per_month * months * (1.0 + severity)
    if rule == "retrograde_gradient":
        b -= 0.4 * severity * recency(memory_age_years)
    return min(max(b, 0.02), 0.99)


def logit(p: float) -> float:
    """log(p / (1 - p)), with p clipped away from 0 and 1."""
    p = min(max(p, 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


def sigmoid(x: float) -> float:
    """Inverse of logit."""
    return 1.0 / (1.0 + math.exp(-x))


def unaided_p(strength: float, r: float, day_noise: float) -> float:
    """True probability of unaided recall (hint level 0) now."""
    p = strength * (FLOOR + (1.0 - FLOOR) * r)
    return min(max(sigmoid(logit(p) + day_noise), 0.01), 0.99)


def hinted_p(p0: float, level: int, hint_benefit: float) -> float:
    """Probability of recall at a given hint level."""
    return min(0.99, p0 + level * hint_benefit)


def updated_stability(
    stability: float, r: float, recalled: bool, level: int, severity: float
) -> float:
    """Stability after a cue: grows after a recall (more if it was hard), shrinks after a miss."""
    if not recalled:
        return max(MIN_STABILITY, stability * MISS_FACTOR)
    return stability * (1.0 + GAIN * (1.0 - r) * (1.0 - level / 4.0) * (1.0 - 0.5 * severity))
