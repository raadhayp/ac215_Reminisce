# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""One complete retrieval flow per synthetic family, saved as evidence (`make demo`).

For each family: a plain-language query goes to POST /retrieve; the API embeds it with
bge-small-en-v1.5, searches that family's memory chunks in pgvector, and returns the top-k
events with cosine scores and the exact chunk text. Input and output are written to
docs/examples/retrieval_example.json together with the data version and models used.
"""

import json
import os
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

API = os.environ.get("API_URL", "http://localhost:8000")
OUT = Path(__file__).resolve().parent.parent / "docs" / "examples" / "retrieval_example.json"
QUERIES = [
    {"family_id": "fam-russo", "query": "the wedding day when it rained", "k": 3},
    {"family_id": "fam-okafor", "query": "when did Grace become an American citizen?", "k": 3},
    {"family_id": "fam-marsh", "query": "ice fishing with her father on the lake", "k": 3},
]


def call(path: str, body: dict | None = None) -> dict:
    """GET or POST JSON to the API."""
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(  # noqa: S310 — API_URL is our own local service
        f"{API}{path}", data=data, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 — local API
        return json.loads(response.read())


def main() -> int:
    """Run every query and write the evidence file."""
    try:
        run = call("/runs/latest")
    except OSError as exc:
        print(
            f"API not reachable at {API} ({exc}). Start the stack with `make run`.", file=sys.stderr
        )
        return 1
    examples = []
    for query in QUERIES:
        response = call("/retrieve", query)
        examples.append({"request": query, "response": response})
        top = response["results"][0]
        print(f"{query['family_id']}: {query['query']!r} -> {top['title']!r} ({top['score']})")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(
            {
                "description": (
                    "POST /retrieve: query -> embedding -> family-scoped pgvector cosine "
                    "search -> top-k memory events with scores and exact chunk text"
                ),
                "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "data_version": run["data_version"],
                "git_commit": run["git_commit"],
                "models": run["models"],
                "examples": examples,
            },
            indent=2,
        )
        + "\n"
    )
    print(f"wrote {OUT.relative_to(Path.cwd()) if OUT.is_relative_to(Path.cwd()) else OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
