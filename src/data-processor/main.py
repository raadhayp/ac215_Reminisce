"""data-processor service (FastAPI, port PROCESSOR_PORT).

On startup it processes every pending upload (the batch the collector registered), and only
then starts accepting requests — so its /health turning green tells docker-compose that the
graph is fully built and the API can start.

Endpoints (internal; the browser never calls these directly):
    GET  /health                    liveness + counts from the startup batch
    POST /process/{media_item_id}   process one new upload in the background (202)
"""

from collections import Counter
from contextlib import asynccontextmanager

import psycopg
from fastapi import BackgroundTasks, FastAPI, HTTPException

import orchestrator
from reminisce_common import db
from reminisce_common.config import get_settings
from reminisce_common.embeddings import embed
from reminisce_common.logging import log, log_step, setup_logging

SERVICE = "data-processor"
state: dict = {"batch": {}}


def run_batch(pool, logger) -> dict:
    """Process all pending uploads sequentially; one failure never stops the batch."""
    statuses: Counter = Counter()
    pending = orchestrator.pending_uploads(pool)
    with log_step(logger, "batch", count=len(pending)):
        for item_id in pending:
            statuses[orchestrator.process_item(pool, item_id, logger)] += 1
    counts = {"processed": statuses["done"], "failed": statuses["failed"]}
    orchestrator.record_batch(pool, counts)
    return counts


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Open the pool, warm the embedding model, run the startup batch, then serve."""
    settings = get_settings()
    logger = setup_logging(SERVICE, settings.log_dir, settings.log_level)
    pool = db.make_pool(settings)
    embed(["warm up"])  # load the ONNX model once, before the first real item
    state.update(pool=pool, logger=logger)
    state["batch"] = run_batch(pool, logger) if settings.startup_batch else {"skipped": True}
    log(
        logger,
        f"startup batch finished: {state['batch']}",
        step="batch",
        mock_models=settings.mock_models,
    )
    yield
    pool.close()


app = FastAPI(title="Reminisce data-processor", version="0.2.0", lifespan=lifespan)


@app.get("/health")
def health() -> dict:
    """Ready once the startup batch is done (the server only listens after that)."""
    return {
        "status": "ok",
        "service": SERVICE,
        "startup_batch": state["batch"],
        "mock_models": get_settings().mock_models,
    }


@app.post("/process/{media_item_id}", status_code=202)
def process(media_item_id: str, background: BackgroundTasks) -> dict:
    """Queue one uploaded item for processing; poll the API's status endpoint for the result."""
    with state["pool"].connection() as conn:
        try:
            item = db.fetch_one_global(
                conn, "SELECT id, status FROM media_items WHERE id = %(id)s::uuid", id=media_item_id
            )
        except psycopg.DataError as exc:  # not a valid uuid
            raise HTTPException(status_code=404, detail="media item not found") from exc
    if item is None:
        raise HTTPException(status_code=404, detail="media item not found")
    background.add_task(orchestrator.process_item, state["pool"], media_item_id, state["logger"])
    return {"media_item_id": media_item_id, "status": "processing"}
