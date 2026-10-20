# data-collector

One-shot job that runs first in `make run`. It loads family data, validates it, and
registers every photo and voice note in Postgres as a `pending` media item.

| File | Role |
|---|---|
| `main.py` | The job: load → validate → upsert → register → record `pipeline_runs`. |
| `models.py` | Input formats: synthetic `family.json`, real `manifest.yaml`, normalized form. |
| `loaders.py` | Reads both formats; drops real items without `consent: true`. |
| `validate.py` | Cross-field checks (people exist, dates inside lifetimes, plausible ages, files exist). |
| `register.py` | Idempotent upserts (`families`, `people`, `media_items` unique on sha256). |
| `versioning.py` | Data version ID: `syn-<hash>+real-<dvc md5|none>`. |

Run alone (Postgres must be up):

```bash
docker compose up -d postgres
docker compose run --rm data-collector
```

Tests: `uv run pytest` (integration tests use the `reminisce_test` database).
