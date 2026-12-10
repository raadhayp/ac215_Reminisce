"""POST /retrieve — the RAG retrieval flow.

query text -> embed with EMBEDDING_MODEL (the same model as the chunks)
           -> cosine search in memory_chunks, ALWAYS filtered by family_id
           -> top-k events with similarity scores and the exact chunk text
"""

import psycopg
from fastapi import APIRouter, Depends
from pgvector import Vector

from deps import current_account, get_conn, require_family
from reminisce_common import db
from reminisce_common.config import get_settings
from reminisce_common.embeddings import embed
from reminisce_common.schemas import RetrievedMemory, RetrieveRequest, RetrieveResponse

router = APIRouter(tags=["retrieval"])

SEARCH_SQL = """
    SELECT mc.event_id, e.title, mc.chunk_text,
           1 - (mc.embedding <=> %(vec)s) AS score
    FROM memory_chunks mc
    JOIN memory_events e ON e.id = mc.event_id
    WHERE mc.family_id = %(family_id)s
    ORDER BY mc.embedding <=> %(vec)s
    LIMIT %(k)s
"""


def search(conn: psycopg.Connection, family_id: str, query: str, k: int) -> list[RetrievedMemory]:
    """Top-k memories of one family for a free-text query."""
    [vector] = embed([query])
    rows = db.fetch_all(conn, SEARCH_SQL, family_id=family_id, vec=Vector(vector), k=k)
    return [
        RetrievedMemory(
            event_id=str(r["event_id"]),
            title=r["title"],
            score=round(float(r["score"]), 4),
            chunk_text=r["chunk_text"],
        )
        for r in rows
    ]


@router.post("/retrieve", response_model=RetrieveResponse)
def retrieve(
    body: RetrieveRequest,
    account: dict | None = Depends(current_account),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Semantic search over one family's memories (the same access check as /families/...)."""
    require_family(body.family_id, account, conn)
    results = search(conn, body.family_id, body.query, body.k)
    return RetrieveResponse(
        family_id=body.family_id,
        query=body.query,
        embedding_model=get_settings().embedding_model,
        results=results,
    )
