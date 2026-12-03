"""Chunk building moved to reminisce_common.chunks (the API rebuilds chunks too)."""

from reminisce_common.chunks import (  # noqa: F401  (re-exported for the orchestrator and tests)
    ChunkFact,
    ChunkInput,
    build_chunk_text,
)
