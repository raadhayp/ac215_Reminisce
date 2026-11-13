"""recall-service: predicts how likely a memory is to be recalled unaided right now.

    GET  /health    200 once the model is loaded
    GET  /model     which model is served: version, W&B run, registry alias, data version,
                    training metrics, feature list
    POST /predict   features -> {p, half_life_days, model_version}; one row or a batch

The caller (api-service) builds features with `reminisce_common.features.build_features`, the
same function the trainer used, so serving sees exactly the training features. Every prediction
is logged with the model version, p and latency, never any memory content.
"""

import logging
import math
import time
from contextlib import asynccontextmanager
from typing import Annotated

import loader
import pandas as pd
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints, model_validator

from reminisce_common.features import DELTA
from reminisce_common.http_logging import request_logger
from reminisce_common.logging import log, setup_logging

SERVICE = "recall-service"
MAX_BATCH = 1000

settings = loader.RecallSettings()
logger = setup_logging(SERVICE, settings.log_dir, settings.log_level)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Load the model once at startup; a failure stops the container (no half-up service)."""
    loaded = loader.load(settings)
    app.state.loaded = loaded
    log(
        logger,
        "model loaded",
        model=loaded.version,
        source=loaded.source,
        registry_alias=loaded.registry_alias,
    )
    yield


app = FastAPI(
    title="Reminisce recall-service",
    version="0.1.0",
    description="Probability of unaided recall for a memory, from the selected recall model.",
    lifespan=lifespan,
)
app.middleware("http")(request_logger(logger))

# A row needs 17 inputs; the caps stop one request from building a huge frame.
MAX_FEATURES_PER_ROW = 64
FeatureName = Annotated[str, StringConstraints(min_length=1, max_length=64)]
Features = Annotated[dict[FeatureName, float], Field(max_length=MAX_FEATURES_PER_ROW)]


class PredictRequest(BaseModel):
    """Exactly one of `features` (one memory) or `instances` (a batch)."""

    features: Features | None = None
    instances: list[Features] | None = Field(default=None, min_length=1, max_length=MAX_BATCH)

    @model_validator(mode="after")
    def one_of(self) -> "PredictRequest":
        if (self.features is None) == (self.instances is None):
            raise ValueError("send exactly one of 'features' or 'instances'")
        return self


class Prediction(BaseModel):
    p: float
    half_life_days: float | None  # only half-life regression has one


def required_columns(model) -> list[str]:
    """The feature names a request must contain: the model's features plus delta_days."""
    return sorted({*model.features, DELTA} - {"bias"})


def to_frame(rows: list[Features], model) -> pd.DataFrame:
    """Validate rows (all required names, finite numbers) and build the model's input frame."""
    need = required_columns(model)
    for i, row in enumerate(rows):
        missing = [c for c in need if c not in row]
        if missing:
            raise HTTPException(422, f"row {i}: missing features {missing}")
        bad = [k for k, v in row.items() if not math.isfinite(v)]
        if bad:
            raise HTTPException(422, f"row {i}: non-finite values for {bad}")
        if row[DELTA] < 0:
            raise HTTPException(422, f"row {i}: {DELTA} must be >= 0")
    # Only the columns the model reads (plus a caller-sent log delta); extra keys are ignored.
    keep = [*need, "log_delta_days"]
    df = pd.DataFrame([{"bias": 1.0, **{k: row[k] for k in keep if k in row}} for row in rows])
    if "log_delta_days" not in df:
        df["log_delta_days"] = df[DELTA].clip(lower=0).map(math.log1p)
    return df


@app.get("/")
def root():
    """Service name and where to start, so the bare URL is not a 404."""
    return {"service": SERVICE, "docs": "/docs", "health": "/health", "model": "/model"}


@app.get("/health")
def health(request: Request):
    """200 with the served model version (the model loads before the app accepts traffic)."""
    return {"status": "ok", "service": SERVICE, "model_version": request.app.state.loaded.version}


@app.get("/model")
def model_info(request: Request):
    """What is being served and where it came from."""
    loaded = request.app.state.loaded
    meta = loaded.meta
    return {
        "model_version": loaded.version,
        "family": meta["family"],
        "params": meta.get("params"),
        "features": meta["features"],
        "required_inputs": required_columns(loaded.model),
        "data_version": meta.get("data_version"),
        "git_commit": meta.get("git_commit"),
        "trained_at": meta.get("trained_at"),
        "wandb_run_url": meta.get("wandb_run_url"),
        "registry": {
            "source": loaded.source,
            "alias": loaded.registry_alias,
            "version": loaded.registry_version,
        },
        "metrics": meta.get("metrics", {}),
    }


@app.post("/predict")
def predict(body: PredictRequest, request: Request):
    """p of unaided recall now (and the half-life for HLR) for one row or a batch."""
    loaded = request.app.state.loaded
    rows = [body.features] if body.features is not None else body.instances
    start = time.perf_counter()
    df = to_frame(rows, loaded.model)
    ps = loaded.model.predict_proba(df)
    half = loaded.model.half_life(df) if hasattr(loaded.model, "half_life") else None
    ms = round((time.perf_counter() - start) * 1000, 2)
    preds = [
        Prediction(p=float(p), half_life_days=float(half[i]) if half is not None else None)
        for i, p in enumerate(ps)
    ]
    for pred in preds:  # one line per prediction: the source of the p-distribution metric
        log(
            logger,
            "prediction",
            logging.INFO,
            step="predict",
            model=loaded.version,
            p=round(pred.p, 4),
            latency_ms=ms,
            batch_size=len(preds),
        )
    if body.features is not None:
        return {**preds[0].model_dump(), "model_version": loaded.version}
    return {"predictions": [p.model_dump() for p in preds], "model_version": loaded.version}
