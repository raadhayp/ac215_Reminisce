"""api-service: the FastAPI gateway between the React frontend and everything else.

The browser only ever talks to this service (through nginx at /api). It reads the memory
graph from Postgres, embeds search queries for retrieval, saves uploads to storage, and
asks the data-processor to process them. Interactive docs at /docs.
"""

import logging
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

import adaptive
import auth
import chat
import clinician
import duplicates
import media_flags
import queries
import retrieval
import review
import schedule
import sessions
import uploads
from deps import current_account, get_conn, parse_uuid, require_family
from reminisce_common import db
from reminisce_common.config import get_settings
from reminisce_common.embeddings import embed
from reminisce_common.http_logging import request_logger
from reminisce_common.logging import log, setup_logging

SERVICE = "api-service"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Open the connection pool and load the embedding model once."""
    settings = get_settings()
    logger = setup_logging(SERVICE, settings.log_dir, settings.log_level)
    app.state.pool = db.make_pool(settings)
    embed(["warm up"])
    log(
        logger,
        "api ready",
        model=settings.embedding_model,
        storage=settings.storage_backend,
        recall_service=bool(settings.recall_service_url),
        public_demo=settings.public_demo,
    )
    yield
    app.state.pool.close()


app = FastAPI(
    title="Reminisce API",
    version="0.3.0",
    description=(
        "Family-verified memory graph: memories, uploads, retrieval, and recall sessions "
        "(fixed-hint baseline and adaptive, driven by the recall model)."
    ),
    lifespan=lifespan,
)
# Logged after setup_logging configures it in lifespan; the handler is looked up per request.
app.middleware("http")(request_logger(logging.getLogger(SERVICE)))

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@app.middleware("http")
async def same_origin_writes(request: Request, call_next):
    """Refuse a write sent by a page on another host (cross-site request forgery).

    Browsers send Origin with every POST/PATCH/DELETE. SameSite=Lax alone does not cover
    *.sslip.io (not a public suffix, so other sslip.io hosts count as same-site). nginx passes
    the browser's host as X-Forwarded-Host; requests without Origin (curl, tests) are allowed.
    """
    origin = request.headers.get("origin")
    if request.method not in SAFE_METHODS and origin:
        host = request.headers.get("x-forwarded-host") or request.headers.get("host")
        if urlsplit(origin).netloc != host:
            return JSONResponse(status_code=403, content={"detail": "cross-site request refused"})
    return await call_next(request)


app.include_router(auth.router)
app.include_router(uploads.router)
app.include_router(duplicates.router)
app.include_router(retrieval.router)
app.include_router(sessions.router)
app.include_router(adaptive.router)
app.include_router(review.router)
app.include_router(schedule.router)
app.include_router(clinician.router)
app.include_router(chat.router)
app.include_router(media_flags.router)


@app.get("/", tags=["meta"])
def root():
    """Service name and where to start, so the bare URL is not a 404."""
    return {"service": SERVICE, "docs": "/docs", "health": "/health", "families": "/families"}


@app.get("/health", tags=["meta"])
def health():
    """200 if the API can reach Postgres, 503 otherwise (used by Docker / Kubernetes probes)."""
    try:
        with app.state.pool.connection(timeout=3) as conn:
            conn.execute("SELECT 1")
    except Exception:
        return JSONResponse({"status": "degraded", "database": "unreachable"}, status_code=503)
    return {"status": "ok", "database": "ok", "service": SERVICE}


@app.get("/runs/latest", tags=["meta"])
def runs_latest(conn: psycopg.Connection = Depends(get_conn, scope="function")):
    """Data version, git commit and model versions of the latest pipeline run (UI footer)."""
    run = queries.latest_run(conn)
    if run is None:
        raise HTTPException(status_code=404, detail="no pipeline run yet")
    return {**run, "id": str(run["id"])}


@app.get("/families", tags=["families"])
def families(
    account: dict | None = Depends(current_account),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Demo families plus the caller's own private families (those first, `mine` true)."""
    return queries.list_families(conn, account["id"] if account else None)


@app.get("/families/{family_id}/people", tags=["families"])
def people(
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    return queries.list_people(conn, family_id)


@app.get("/families/{family_id}/memories", tags=["memories"])
def memories(
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Every memory event with people, media and facts (verified / unverified / conflicts)."""
    return queries.memories(conn, family_id)


@app.get("/families/{family_id}/memories/{event_id}", tags=["memories"])
def memory(
    event_id: str,
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """One memory event with its people, media and facts (404 if not this family's)."""
    found = queries.memories(conn, family_id, parse_uuid(event_id, "memory"))
    if not found:
        raise HTTPException(status_code=404, detail="memory not found")
    return found[0]
