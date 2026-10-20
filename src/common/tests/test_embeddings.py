"""Embeddings are 384-dim, unit length, and rank related text higher."""

import math

from reminisce_common.embeddings import EMBEDDING_DIM, cosine, embed


def test_embed_shape_and_similarity():
    a, b, c = embed(
        [
            "Grandma's wedding at the church in the rain",
            "A rainy wedding day at the church",
            "Ice fishing on a frozen lake",
        ]
    )
    assert len(a) == EMBEDDING_DIM
    assert math.isclose(sum(x * x for x in a), 1.0, rel_tol=1e-4)
    assert cosine(a, b) > cosine(a, c)
    assert embed([]) == []
