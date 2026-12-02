# data-collector

One-shot job that runs first in `make run`. It loads family data, validates it, and
registers every photo and voice note in Postgres as a `pending` media item.

| File | Role |
|---|---|
| `main.py` | The job: load → validate → upsert → register → record `pipeline_runs`. |
| `loaders.py` | Reads seed and generated `family.json` files (per `SYNTHETIC_SETS`) and real `manifest.yaml` files; drops real items without `consent: true`. |
| `register.py` | Idempotent upserts (`families`, `people`, `media_items` unique on family + file sha256 + uploader, so the same photo from two relatives is two uploads). |
| `intake.py` | Laptop-only CLI for adding consented real memories (`make intake ARGS=...`); strips photo metadata. Not copied into the image. |
| `followup.py` | Laptop-only CLI for the pilot follow-up calls: `transcribe` (local faster-whisper, word timestamps), `draft` (segment each call into its memories, rule-based scores, optional OpenAI pass with `--llm`), `load` (read `review.csv`: rows confirmed by a person, or with `--allow-unconfirmed` machine-scored rows, as in wave 2 where a blind second model and rubric adjudication replaced human review (`scored_by: llm-crosschecked`); write `attempts.parquet` + `manifest.json`, `--to-db` writes the rows). Personal files stay in `FOLLOWUP_WORK_DIR`, outside the repo. Not copied into the image. |
| `followup_score.py`, `followup_llm.py` | The rule-based draft scorer and the optional LLM pass used by `followup.py draft`. |
| `followup_loader.py` | Turns confirmed review rows into real `sessions` + `recall_attempts` (real call times as `started_at`/`created_at`) and new details into unverified `transcript` facts. Idempotent. |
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
| `FOLLOWUP_WORK_DIR` | `followup.py` only: private working folder outside the repo (default `~/reminisce-followup-review`) |
| `FOLLOWUP_WHISPER_MODEL` | `followup.py transcribe`: faster-whisper model (default `large-v3-turbo`) |
| `FOLLOWUP_LLM_MODEL`, `FOLLOWUP_LLM_PRICE_IN`, `FOLLOWUP_LLM_PRICE_OUT`, `FOLLOWUP_LLM_BUDGET_USD` | `followup.py draft --llm`: OpenAI model, its USD price per 1M tokens (for the estimate), and the spend cap (default 3) |

Defaults are in `.env.example`; docker compose passes them in.

Follow-up scoring (laptop only):

```bash
cd src/data-collector
uv run --frozen --group transcribe python followup.py transcribe \
    --calls-dir "<folder of call recordings>" --parsed <pilot review parsed.json>
uv run --frozen python followup.py draft --real-dir ../../data/raw/real [--llm]
# planned: a person checks every row of $FOLLOWUP_WORK_DIR/review.csv and sets confirmed=yes
# (wave 2 had no human review: load --allow-unconfirmed after the second-model cross-check)
uv run --frozen python followup.py load [--out-dir ../../data/raw/real/followup] [--to-db]
```

Tests: `uv run --frozen pytest` from this folder (integration tests use the `reminisce_test`
database), or `make test`.
