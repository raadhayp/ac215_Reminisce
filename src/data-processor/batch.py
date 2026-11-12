"""Batch mode for the data-processor (PROCESSOR_MODE=batch): process pending uploads, then exit.

Used by the Cloud Run Job `data-processor-batch`, which runs after the collector job. The
default mode (`serve`, in main.py) runs the same batch at startup and then serves requests.
One failed item never stops the batch; the exit code is 0 unless the batch itself crashes.
"""

import sys

from main import SERVICE, run_batch
from reminisce_common import db
from reminisce_common.config import get_settings
from reminisce_common.embeddings import embed
from reminisce_common.logging import log, setup_logging


def main() -> int:
    """Run one batch over every pending upload and log the counts."""
    settings = get_settings()
    logger = setup_logging(SERVICE, settings.log_dir, settings.log_level)
    pool = db.make_pool(settings)
    try:
        embed(["warm up"])  # load the ONNX model once, before the first item
        counts = run_batch(pool, logger)
    finally:
        pool.close()
    log(logger, f"batch finished: {counts}", step="batch", mock_models=settings.mock_models)
    return 0


if __name__ == "__main__":
    sys.exit(main())
