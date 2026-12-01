"""Chunk building moved to reminisce_common.chunks (the API rebuilds chunks too)."""

from reminisce_common.chunks import (  # noqa: F401  (re-exported for steps and tests)
    CHUNK_STRATEGY_VERSION,
    ChunkFact,
    ChunkInput,
    build_chunk_text,
)
