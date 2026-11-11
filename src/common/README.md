# reminisce-common

Shared Python package used by `data-collector`, `data-processor`, `api-service` and
`synthetic-generator`
(as a uv path dependency, so every service builds against the same code).

| Module | What it does |
|---|---|
| `config.py` | Every setting from environment variables (pydantic-settings). |
| `db.py` | psycopg 3 helpers. Family-scoped helpers require `family_id` and reject SQL without `%(family_id)s`. |
| `logging.py` | JSON logs to stdout and `logs/<service>.jsonl`; `log_step` times pipeline steps. |
| `embeddings.py` | `embed(texts)` with fastembed `BAAI/bge-small-en-v1.5` (384-dim, ONNX). |
| `schemas.py` | Pydantic models: family input, model outputs, API contracts. |
| `family_data.py` | File formats: synthetic `family.json`, real `manifest.yaml`, and the normalized `CollectedFamily`. |
| `validation.py` | Cross-field checks on a `CollectedFamily` (people exist, dates inside lifetimes, plausible ages, files exist). |
| `dates.py` | Date parsing and the life-period rule (childhood / young adult / midlife / recent). |
| `storage.py` | `save()` / `open()` for `local` and `gcs` backends (`STORAGE_BACKEND`). |
| `envfile.py` | Reads `.env.example` and `.env` (layered like docker compose) for host-side tests and scripts. |
| `testing.py` | Test settings (defaults from `.env.example`) and a reset helper for the `*_test` database. |

Extras: `[embeddings]` (fastembed) and `[gcs]` (google-cloud-storage), so the collector
image stays small.

```bash
uv sync --all-extras
uv run pytest          # integration tests need `docker compose up -d postgres`
```
