"""Text embeddings with fastembed (ONNX runtime, no torch).

Model: BAAI/bge-small-en-v1.5 by default (EMBEDDING_MODEL) — 384 dimensions, small enough to
run on a laptop CPU, and strong on English retrieval benchmarks for its size. The Docker
images download the model at build time (FASTEMBED_CACHE_PATH), so containers need no
network access at runtime.
"""

import math
import os
from functools import lru_cache

from reminisce_common.config import get_settings

EMBEDDING_DIM = 384


@lru_cache(maxsize=2)
def _load(model_name: str):
    """Load the ONNX model once per process (it takes about a second)."""
    from fastembed import TextEmbedding  # imported lazily: only services that embed need it

    return TextEmbedding(model_name=model_name, cache_dir=os.environ.get("FASTEMBED_CACHE_PATH"))


def _normalize(vector: list[float]) -> list[float]:
    """Scale to unit length so cosine similarity equals the dot product."""
    norm = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [x / norm for x in vector]


def embed(texts: list[str], model_name: str | None = None) -> list[list[float]]:
    """Embed a batch of texts; returns one unit-length 384-dim vector per text."""
    if not texts:
        return []
    model = _load(model_name or get_settings().embedding_model)
    return [_normalize([float(x) for x in vec]) for vec in model.embed(texts)]


def cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity of two vectors."""
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0
