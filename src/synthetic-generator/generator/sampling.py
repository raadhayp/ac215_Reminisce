"""Seeded sampling helpers.

`allocate` is stratified sampling: instead of drawing each family's category independently
(where 30 draws can easily miss a 10% category), it hands out exact counts proportional to
the weights and then shuffles them. The realized mix matches the config up to rounding.
"""

import random


def rng_for(seed: int, *parts: object) -> random.Random:
    """A separate random stream for each named purpose.

    Seeding with a string is deterministic across runs and machines (Python hashes it with
    sha512), and separate streams mean adding a family never changes the families before it.
    """
    return random.Random(":".join([str(seed), *map(str, parts)]))


def allocate(shares: dict[str, float], n: int, rng: random.Random) -> list[str]:
    """Exactly n labels with counts proportional to `shares` (largest remainder), shuffled."""
    keys = sorted(shares)
    exact = {k: shares[k] * n for k in keys}
    counts = {k: int(exact[k]) for k in keys}
    leftover = n - sum(counts.values())
    by_remainder = sorted(keys, key=lambda k: (-(exact[k] - counts[k]), k))
    for k in by_remainder[:leftover]:
        counts[k] += 1
    labels = [k for k in keys for _ in range(counts[k])]
    rng.shuffle(labels)
    return labels


def weighted_choice(rng: random.Random, weights: dict[str, float]) -> str:
    """One key, drawn with probability proportional to its weight (sorted for stability)."""
    keys = sorted(k for k, w in weights.items() if w > 0)
    return rng.choices(keys, weights=[weights[k] for k in keys])[0]
