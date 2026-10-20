# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Wait until the data-processor's startup batch has finished (used by `make warm-cache`).

The processor only starts answering /health after its batch is done, so we poll it.
"""

import json
import os
import sys
import time
import urllib.request

URL = os.environ.get("PROCESSOR_URL", "http://localhost:8100") + "/health"
TIMEOUT_S = 45 * 60


def main() -> int:
    """Poll /health every 5 s; print the batch counts when ready."""
    start = time.time()
    while time.time() - start < TIMEOUT_S:
        try:
            with urllib.request.urlopen(URL, timeout=5) as response:  # noqa: S310 — local URL
                body = json.loads(response.read())
            print(f"batch finished after {time.time() - start:.0f}s: {body['startup_batch']}")
            return 0 if body["startup_batch"].get("failed", 0) == 0 else 1
        except OSError:
            time.sleep(5)
    print("timed out waiting for the processor batch", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
