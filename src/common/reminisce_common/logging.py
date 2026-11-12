"""Structured JSON logs to stdout and logs/<service>.jsonl.

Every line has the same fields — ts, level, service, run_id, item_id, step, duration_ms,
model, msg — so a log line can be traced back to a pipeline run and a media item.
stdout matters for Cloud Run: Cloud Logging ingests JSON lines automatically.
Each line also carries the fields Cloud Logging reads natively: `severity` (so the level shows
up as a level, not as text), `message` (the line's summary in Logs Explorer), and, for HTTP
requests, `httpRequest` and `logging.googleapis.com/trace` (see `reminisce_common.http_logging`).

Privacy rule: log ids (person, fact, media item), never names, notes or fact values. Logs are
copied to places (Cloud Logging, CI artifacts) that the memory graph's access rules don't cover.
"""

import json
import logging
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

FIELDS = ("run_id", "item_id", "step", "duration_ms", "model")


class JsonFormatter(logging.Formatter):
    """Render a log record as one JSON object per line."""

    def __init__(self, service: str):
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        """Build the JSON line from the record and any `extra={"fields": {...}}`."""
        extra = getattr(record, "fields", {}) or {}
        line: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "service": self.service,
            **{field: extra.get(field) for field in FIELDS},
            "msg": record.getMessage(),
            # Cloud Logging's own field names (same values as level and msg)
            "severity": record.levelname,
            "message": record.getMessage(),
        }
        line.update({k: v for k, v in extra.items() if k not in FIELDS})
        if record.exc_info:
            line["error"] = self.formatException(record.exc_info)
        return json.dumps(line, default=str)


def setup_logging(service: str, log_dir: Path | None = None, level: str = "INFO") -> logging.Logger:
    """Configure the service logger once: JSON to stdout, plus a .jsonl file if possible."""
    logger = logging.getLogger(service)
    if logger.handlers:
        return logger
    logger.setLevel(level)
    logger.propagate = False
    formatter = JsonFormatter(service)
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stdout)]
    if log_dir is not None:
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            handlers.append(logging.FileHandler(log_dir / f"{service}.jsonl"))
        except OSError:
            pass  # read-only filesystem (e.g. Cloud Run): stdout is enough
    for handler in handlers:
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    return logger


def log(logger: logging.Logger, msg: str, level: int = logging.INFO, **fields: Any) -> None:
    """Log a message with structured fields (run_id, item_id, step, model, ...)."""
    logger.log(level, msg, extra={"fields": fields})


@contextmanager
def log_step(logger: logging.Logger, step: str, **fields: Any) -> Iterator[dict[str, Any]]:
    """Time a pipeline step and log it on completion (or failure) with duration_ms.

    The yielded dict can be updated inside the block to add fields, e.g. the model used.
    """
    extra: dict[str, Any] = {}
    start = time.perf_counter()
    try:
        yield extra
    except Exception as exc:
        duration = round((time.perf_counter() - start) * 1000, 1)
        # The exception text can quote notes or names, so only its type is logged; it is
        # re-raised for the caller, which stores the full error on the item.
        log(
            logger,
            f"{step} failed: {type(exc).__name__}",
            logging.ERROR,
            step=step,
            duration_ms=duration,
            **fields,
            **extra,
        )
        raise
    duration = round((time.perf_counter() - start) * 1000, 1)
    log(logger, f"{step} ok", step=step, duration_ms=duration, **fields, **extra)
