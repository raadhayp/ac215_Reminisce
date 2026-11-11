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

Tests: `uv run pytest` (integration tests use the `reminisce_test` database).
