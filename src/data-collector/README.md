# data-collector

One-shot job that runs first in `make run`. It loads family data, validates it, and
registers every photo and voice note in Postgres as a `pending` media item.

| File | Role |
|---|---|
| `main.py` | The job: load → validate → upsert → register → record `pipeline_runs`. |
| `loaders.py` | Reads seed and generated `family.json` files (per `SYNTHETIC_SETS`) and real `manifest.yaml` files; drops real items without `consent: true`. |
| `register.py` | Idempotent upserts (`families`, `people`, `media_items` unique on family + file sha256 + uploader, so the same photo from two relatives is two uploads). |
| `intake.py` | Laptop-only CLI for adding consented real memories (`make intake ARGS=...`); strips photo metadata. Not copied into the image. |
| `versioning.py` | Data version ID: `syn-<hash>+gen-<hash|none>+real-<dvc md5|none>`. |

The input formats (`reminisce_common.family_data`) and the consistency checks
(`reminisce_common.validation`) live in the shared package, because the synthetic-generator
writes the same formats and runs the same validator.

Run alone (Postgres must be up):

```bash
docker compose up -d postgres
docker compose run --rm data-collector
```

## Environment variables

| Variable | Use |
|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_HOST`, `POSTGRES_PORT` | the database |
| `SYNTHETIC_DIR`, `SYNTHETIC_SETS`, `GENERATED_DIR` | which synthetic families to load (`seed` or `seed,generated`) |
| `REAL_DIR`, `REAL_DVC_FILE` | consented real families and their DVC pointer (for the data version) |
| `TRANSCRIBE_MODEL`, `VLM_MODEL`, `EXTRACTION_MODEL`, `EMBEDDING_MODEL`, `MOCK_MODELS` | recorded in `pipeline_runs.models` |
| `LOG_DIR`, `LOG_LEVEL`, `GIT_COMMIT` | logs and the code version in `pipeline_runs` |
| `DVC_CMD` | `intake.py` only: the dvc command (`make intake` pins a version) |

Defaults are in `.env.example`; docker compose passes them in.

Tests: `uv run --frozen pytest` from this folder (integration tests use the `reminisce_test`
database), or `make test`.
