# reminisce-common

Shared Python package used by every Python service: `data-collector`, `data-processor`,
`api-service`, `synthetic-generator`, `session-simulator`, `model-training` and
`model-deploy` (as a uv path dependency, so every service builds against the same code).
It is a library: it has no Dockerfile and nothing to run on its own.

| Module | What it does |
|---|---|
| `config.py` | Every setting from environment variables (pydantic-settings). |
| `db.py` | psycopg 3 helpers. Family-scoped helpers require `family_id` and reject SQL without `%(family_id)s`. |
| `logging.py` | JSON logs to stdout and `logs/<service>.jsonl`; `log_step` times pipeline steps. |
| `http_logging.py` | One JSON log line per HTTP request (api-service, recall-service), with the Cloud Trace id. |
| `embeddings.py` | `embed(texts)` with fastembed and `EMBEDDING_MODEL` (384-dim, ONNX). |
| `schemas.py` | Pydantic models: family input, model outputs, API contracts. |
| `family_data.py` | File formats: synthetic `family.json`, real `manifest.yaml`, and the normalized `CollectedFamily`. |
| `validation.py` | Cross-field checks on a `CollectedFamily` (people exist, dates inside lifetimes, plausible ages, files exist). |
| `dates.py` | Date parsing, date precision and the life-period rule (childhood / young adult / midlife / recent). |
| `names.py` | Rule-based entity resolution (aliases, honorifics, nickname map), used by the processor and the features. |
| `features.py` | Recall-model features, built the same way from simulated files and from the memory graph. |
| `policy.py` | The adaptive cue policy and the baseline's seeded round-robin order. |
| `scoring.py` | Per-session scores (recall credit, hint cost, resonance, coverage, composite), shared by model-training's evaluation and the api-service progress page. |
| `chunks.py` | Builds and stores the retrieval chunk for a memory event, used by the processor and by the api-service after review changes. |
| `images.py` | Opens untrusted photos with only the JPEG/PNG/WebP decoders and strips their metadata. |
| `storage.py` | `save()`, `read_bytes()` and `local_path()` for `local` and `gcs` backends (`STORAGE_BACKEND`); sha256 helpers. |
| `envfile.py` | Reads `.env.example` and `.env` (layered like docker compose) for host-side tests and scripts. |
| `testing.py` | Test settings (defaults from `.env.example`) and a reset helper for the `*_test` database. |

Extras: `[embeddings]` (fastembed), `[images]` (Pillow) and `[gcs]` (google-cloud-storage),
so each image installs only what it needs.

## Environment variables

Every field of `config.Settings` is one variable; `.env.example` lists them all with their
defaults. Read outside `Settings`:

| Variable | Read by |
|---|---|
| `GCP_PROJECT` | `http_logging.py` (the trace field; empty = no trace id) |
| `FASTEMBED_CACHE_PATH` | `embeddings.py` (model folder; set in the Dockerfiles) |
| `REQUIRE_DB` | `testing.py` (`1` = database tests fail instead of skipping) |

## Tests

```bash
docker compose up -d postgres            # for the integration tests
cd src/common && uv run --frozen pytest  # or `make test` for every service
```
