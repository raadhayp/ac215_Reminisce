# deployment

Everything that puts Reminisce on Google Cloud. From Milestone 5 the app runs on **Google
Kubernetes Engine** (GKE), created by a Pulumi program and redeployed by CD; the Cloud Run
deployment from Milestones 3-4 stays as a manual fallback. Both use the same images, Cloud SQL
(Postgres 17 + pgvector), Artifact Registry, Secret Manager, service accounts and bucket. Every
script is run through a make target from the repo root. The full guide is
[`docs/deployment.md`](../../docs/deployment.md); monitoring is described in
[`docs/monitoring.md`](../../docs/monitoring.md).

| Path | Make target | What it does |
|---|---|---|
| `scripts/bootstrap.sh` | `make gcp-bootstrap` | One-time setup: APIs, the `reminisce-run` service account, secrets; calls `iam_train.sh` |
| `iam_train.sh` | `make train-iam` | Artifact Registry repo, the `reminisce-train` service account (Vertex AI), the `wandb-api-key` secret |
| `scripts/db.sh` | `make gcp-db` | Cloud SQL instance, database and user, then the schema (Cloud Run Job `db-init`) |
| `scripts/cicd.sh` | `make cicd-setup [ARGS=--set-gh-vars]` | One-time: the Workload Identity pool and provider for GitHub Actions (only `cd.yml` and `retrain.yml` on `main`), the `reminisce-deploy` service account and its Cloud Run, Artifact Registry, bucket and Vertex AI roles; prints (or sets) the repository variables |
| `scripts/gke_setup.sh` | `make k8s-setup` | One-time GKE setup: Kubernetes Engine and Compute APIs, the `reminisce-gke-node` service account, the `pulumi-passphrase` secret, `reminisce-run` access to `uploads/`, and the roles `reminisce-deploy` needs to run `pulumi up` |
| `pulumi/` | (through `k8s.sh`) | The Pulumi program: GKE cluster, node pool and workloads ([`pulumi/README.md`](pulumi/README.md)) |
| `scripts/k8s.sh` | `make k8s-preview`, `k8s-up`, `k8s-status`, `k8s-smoke`, `k8s-scale-demo`, `k8s-down` | Runs Pulumi (state in the bucket, passphrase from Secret Manager) and kubectl against the cluster: preview, deploy at `IMAGE_TAG`, status and public URL, smoke test, the recorded scaling demo, destroy. `make qr` draws a QR code of the public URL (`k8s.sh url`) |
| `scripts/deploy.sh` | `make deploy [STEP=build\|data\|migrate\|services\|jobs\|ingest]` | Build and push images (CD uses this step for GKE too); the rest is the Cloud Run deploy: upload the synthetic runtime data, apply migrations, deploy services and jobs, run ingestion |
| `scripts/smoke.sh` | `make smoke-cloud` | Calls the deployed Cloud Run recall-service, api-service and frontend and fails on any error |
| `scripts/pause.sh` | `make cloud-pause`, `make cloud-resume` | Stops or starts Cloud SQL (both deployments use it) |
| `scripts/demo.sh` | `make demo-warm`, `make demo-cold` | Keeps one instance of each user-facing Cloud Run service running, or lets them scale to zero |
| `scripts/monitoring.sh` | `make gcp-monitoring` | Log-based metrics (`monitoring/metrics/`), the dashboard and the 5xx alert (Cloud Run resources only, see `docs/monitoring.md`) |
| `scripts/teardown.sh` | `make cloud-teardown` | Deletes everything the deploys created except the bucket, GKE first (`k8s.sh down`), then Cloud Run, Cloud SQL, images, secrets, service accounts and the CI/CD identity (asks first) |
| `scripts/common.sh` | (sourced) | Loads the settings below; shared helpers |

A first GKE deploy, in order: `make gcp-bootstrap`, `make gcp-db`, `make cicd-setup`,
`make k8s-setup`, `make deploy STEP=build`, `make k8s-up`, then `make k8s-status` and
`make k8s-smoke`. After that, CD redeploys on every green push to `main`. A first Cloud Run
deploy: `make gcp-bootstrap`, `make gcp-db`, `make deploy`, `make gcp-monitoring`,
`make smoke-cloud`.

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
| `IMAGE_TAG` | the image tag `make deploy` and `make k8s-up` deploy (default: the current commit) |
| `REPLICAS` | `make k8s-scale-demo`: api-service replicas to scale to (default 6) |
| `YES` | `make k8s-down`: `YES=1` destroys without asking (`cloud-teardown` sets it after its own question) |
| `SMOKE_FAMILY` | family the smoke tests query (`make smoke-cloud`, `make k8s-smoke`; default `fam-russo`) |
| `ALERT_EMAIL` | recipient of the 5xx alert (default: the signed-in gcloud account) |
| `WANDB_API_KEY` | `make train-iam` only, to create the `wandb-api-key` secret (the Makefile loads `.env`) |
| `OPENAI_API_KEY` | `make gcp-bootstrap` only, to create the optional `openai-api-key` secret (the cloud runs in mock mode) |

Secrets (`db-password`, `wandb-api-key`, `pulumi-passphrase`, optional `openai-api-key`) live
in Secret Manager. `deploy.sh` passes `db-password` and `wandb-api-key` to the Cloud Run
services by name (`--set-secrets`); on GKE the Pulumi program copies `db-password` into a
Kubernetes Secret (encrypted in the Pulumi state with `pulumi-passphrase`). No secret value is
written to a file.
