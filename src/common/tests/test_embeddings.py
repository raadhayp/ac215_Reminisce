"""Embeddings are 384-dim, unit length, and rank related text higher."""

import math

from reminisce_common.embeddings import embed


def dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def test_embed_shape_and_similarity():
    a, b, c = embed(
        [
            "Grandma's wedding at the church in the rain",
            "A rainy wedding day at the church",
            "Ice fishing on a frozen lake",
        ]
    )
    assert len(a) == 384  # memory_chunks.embedding is vector(384)
    assert math.isclose(dot(a, a), 1.0, rel_tol=1e-4)
    assert dot(a, b) > dot(a, c)  # unit vectors: the dot product is the cosine
    assert embed([]) == []
