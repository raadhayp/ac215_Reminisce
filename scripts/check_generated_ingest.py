# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Check that generated families were ingested next to the seed set (`make e2e-generated`).

Run after `SYNTHETIC_SETS=seed,generated docker compose up`. Passes when:
- the latest pipeline run's data version has a gen- part (not gen-none);
- every seed family and at least one gen- family is served by the API;
- every gen- family has memories in the graph.
"""

import json
import os
import sys
import urllib.request

API = os.environ.get("API_URL", "http://localhost:8000")
SEED = {"fam-marsh", "fam-okafor", "fam-russo"}


def get(path: str):
    """GET JSON from the API."""
    with urllib.request.urlopen(API + path, timeout=30) as response:  # noqa: S310 — local URL
        return json.loads(response.read())


def main() -> int:
    """Check the API; print the problems and exit 1 if there are any."""
    problems = []
    version = get("/runs/latest")["data_version"]
    if "+gen-none+" in version:
        problems.append(f"data version {version} says no generated data was loaded")
    families = {f["id"] for f in get("/families")}
    generated = sorted(f for f in families if f.startswith("gen-"))
    if not SEED <= families:
        problems.append(f"seed families missing: {sorted(SEED - families)}")
    if not generated:
        problems.append("no gen- families served")
    for family_id in generated:
        memories = get(f"/families/{family_id}/memories")
        if not memories:
            problems.append(f"{family_id} has no memories")
    print(f"data version {version}; generated families: {generated}")
    for problem in problems:
        print(f"FAIL: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
