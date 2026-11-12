# deployment

Shell scripts that put Reminisce on Google Cloud: Cloud Run services and jobs, Cloud SQL
(Postgres 17 + pgvector), Artifact Registry, Secret Manager, service accounts and Cloud
Monitoring. Every script is run through a make target from the repo root. The full guide is
[`docs/deployment.md`](../../docs/deployment.md); monitoring is described in
[`docs/monitoring.md`](../../docs/monitoring.md).

| Script | Make target | What it does |
|---|---|---|
| `scripts/bootstrap.sh` | `make gcp-bootstrap` | One-time setup: APIs, the `reminisce-run` service account, secrets; calls `iam_train.sh` |
| `iam_train.sh` | `make train-iam` | Artifact Registry repo, the `reminisce-train` service account (Vertex AI), the `wandb-api-key` secret |
| `scripts/db.sh` | `make gcp-db` | Cloud SQL instance, database and user, then the schema (Cloud Run Job `db-init`) |
| `scripts/deploy.sh` | `make deploy [STEP=build\|data\|services\|jobs\|ingest]` | Build and push images, upload the synthetic runtime data, deploy services and jobs, run ingestion |
| `scripts/smoke.sh` | `make smoke-cloud` | Calls the deployed recall-service and api-service and prints the responses |
| `scripts/pause.sh` | `make cloud-pause`, `make cloud-resume` | Stops or starts Cloud SQL |
| `scripts/demo.sh` | `make demo-warm`, `make demo-cold` | Keeps one instance of each user-facing service running, or lets them scale to zero |
| `scripts/monitoring.sh` | `make gcp-monitoring` | Log-based metrics (`monitoring/metrics/`), the dashboard and the 5xx alert |
| `scripts/teardown.sh` | `make cloud-teardown` | Deletes everything the deploy created except the bucket (asks first) |
| `scripts/common.sh` | (sourced) | Loads the settings below; shared helpers |

A first deploy, in order: `make gcp-bootstrap`, `make gcp-db`, `make deploy`,
`make gcp-monitoring`, `make smoke-cloud`.

## Settings

Nothing secret is stored here. `scripts/common.sh` reads:

1. `GCP_PROJECT`, `GCP_REGION` (default `us-east1`), `GCS_BUCKET`, `WANDB_ENTITY`,
   `WANDB_BASE_URL` and `EMBEDDING_MODEL` from the repo's `.env`;
2. every other setting from the shell environment if set, else `config.env` (your copy,
   if present), else `config.env.example` (the committed defaults: repository, Cloud SQL
   instance and tier, service accounts, data sets, model IDs, the W&B registry artifact).

Read from the shell environment only:

| Variable | Use |
|---|---|
| `IMAGE_TAG` | `make deploy` redeploys images built for this commit (default: the current commit) |
| `SMOKE_FAMILY` | family the smoke test queries (default `fam-russo`) |
| `ALERT_EMAIL` | recipient of the 5xx alert (default: the signed-in gcloud account) |
| `WANDB_API_KEY` | `make train-iam` only, to create the `wandb-api-key` secret (the Makefile loads `.env`) |
| `OPENAI_API_KEY` | `make gcp-bootstrap` only, to create the optional `openai-api-key` secret (the cloud runs in mock mode) |

Secrets (`db-password`, `wandb-api-key`, optional `openai-api-key`) live in Secret Manager.
`deploy.sh` passes `db-password` and `wandb-api-key` to the services by name
(`--set-secrets`); no secret value is written to a file.
