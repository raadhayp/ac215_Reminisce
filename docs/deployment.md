# Deployment (Google Cloud)

The same containers that `make run` starts locally run in Google Cloud, against Cloud SQL, with
the synthetic dataset mounted from our bucket. From Milestone 5 they run on **Google
Kubernetes Engine** (GKE), created and updated by a Pulumi program and redeployed
by CD on every green push to `main`. The Cloud Run deployment from Milestones 3-4 is kept as a manual
fallback ([below](#cloud-run-deployment--fallback)). The cloud is an extra deployment:
everything still runs locally in mock mode with no credentials.

Project `reminisce-512220`, region `us-east1`, GKE zone `us-east1-b`. Settings come from `.env`
(`GCP_PROJECT`, `GCP_REGION`, `GCS_BUCKET`),
[`src/deployment/config.env.example`](../src/deployment/config.env.example) (instance names,
tier, caps; copy it to `config.env` to override) and, for GKE, the Pulumi stack config
([`src/deployment/pulumi/README.md`](../src/deployment/pulumi/README.md)). Nothing in them is
secret.

## Kubernetes (GKE) deployment — primary from Milestone 5

### The cluster

```
https://<ip>.sslip.io   global static IP -> GKE Ingress (Google's external Application Load Balancer,
                        managed certificate, HTTP -> HTTPS redirect)
  -> frontend (nginx) -> api-service -> recall-service
                                     \-> data-processor
  api-service, data-processor, db-migrate -> Cloud SQL (Auth Proxy sidecar on 127.0.0.1:5432)
  api-service, data-processor -> gs://<bucket>/runtime/{synthetic,cache} (FUSE, read-only)
  api-service, data-processor -> gs://<bucket>/uploads/ (new uploads)
```

| Piece | What it is |
|---|---|
| Cluster `reminisce` | zonal GKE Standard cluster in `us-east1-b`, REGULAR release channel, Workload Identity and the Cloud Storage FUSE CSI driver on |
| Node pool `reminisce-pool` | `e2-standard-2` nodes, 50 GB balanced disk, cluster autoscaler between 1 and 3 nodes, auto-repair and auto-upgrade, running as `reminisce-gke-node` |
| Namespace `reminisce` | four Deployments with a ClusterIP Service each: `frontend`, `api-service`, `recall-service`, `data-processor` (1 replica each by default), and the migration Job |
| `db-migrate-<hash>` Job | applies `db/init.sql` (empty database only) and every `db/migrations/*.sql`; named after the SQL's hash, so it runs again only when the SQL changes |
| Ingress `frontend` | the only way in from outside; the other services are reachable only inside the cluster |

The images are the ones `make deploy STEP=build` pushes to Artifact Registry, tagged with the
commit. How the code stays the same as locally and on Cloud Run:

- **Database**: a Cloud SQL Auth Proxy runs next to each database pod as a native sidecar, so
  `POSTGRES_HOST=127.0.0.1`. The app starts only after the proxy is ready.
- **Identity**: every pod runs as the Kubernetes service account `reminisce/reminisce`, which
  Workload Identity maps to `reminisce-run`, the same Google identity Cloud Run uses. No key
  file.
- **Data**: the bucket's `runtime/synthetic` and `runtime/cache` are mounted read-only at
  `/data/synthetic` and `/data/cache` through Cloud Storage FUSE, as on Cloud Run.
- **Uploads**: api-service and data-processor run in different pods with no shared disk, so
  new uploads go to `gs://<bucket>/uploads/` (`STORAGE_BACKEND=gcs`).
- **Model**: recall-service serves the model that `models/recall/production.json` names when
  `pulumi up` runs (only a model that passed the pipeline's gate is ever written there).
- **Rollouts**: a new image tag replaces pods one at a time (`maxSurge 1`, `maxUnavailable 0`),
  so a deploy has no downtime. Readiness is each service's health check; a paused database
  takes pods out of the load balancer without restarting them.
- **Hardening**: pods run as a non-root numeric user, drop every Linux capability, use the
  RuntimeDefault seccomp profile and mount no Kubernetes API token.

The cluster serves the same synthetic families and the same settings as Cloud Run
(`PUBLIC_DEMO=true`, `MOCK_MODELS=true` everywhere except Ask). On top of that, Milestone 5 accounts
and private families work there: a private family is visible only to its members, and members
may review and run sessions in it. Photo uploads stay off on the public demo, for private
families too, unless `PUBLIC_DEMO_UPLOADS=true` (the Pulumi program does not set it).

### Pulumi state and passphrase

The program is in [`src/deployment/pulumi/`](../src/deployment/pulumi/), stack `prod`. Its state
is in our bucket (`gs://<bucket>/pulumi`), not Pulumi Cloud, and the secrets in it (the database
password) are encrypted with a random passphrase kept in the Secret Manager secret
`pulumi-passphrase`. `src/deployment/scripts/k8s.sh` reads both, so a laptop and CD share one
state with no extra account and no GitHub secret.

### First deploy

In this order (once per project; each step is safe to re-run):

```bash
make gcp-bootstrap    # APIs, Artifact Registry, reminisce-run, secrets (as for Cloud Run)
make gcp-db           # Cloud SQL instance, database and user
make cicd-setup       # Workload Identity Federation for GitHub, reminisce-deploy [ARGS=--set-gh-vars]
make k8s-setup        # GKE APIs, reminisce-gke-node, pulumi-passphrase, uploads/ access, CD's GKE roles
make deploy STEP=build    # build and push the images at this commit (needs a clean src/)
make deploy STEP=data     # upload the runtime data the pods mount
make deploy STEP=jobs && make deploy STEP=ingest   # fill the database (Cloud Run Jobs; see below)
make k8s-up           # pulumi up: cluster, node pool, workloads (about 10 minutes)
make k8s-status       # nodes, pods, services, the public URL and the certificate's status
make k8s-smoke        # page, API health, one family's next cue, review queue and media flags
```

The `data`, `jobs` and `ingest` steps are only needed when the database is empty: GKE has no
ingestion job of its own and reads what the Cloud Run `data-collector` and
`data-processor-batch` jobs loaded (already done if Cloud Run was deployed).
`make k8s-setup` must run after `make cicd-setup`, because it grants roles to
`reminisce-deploy`. `make k8s-up` refuses an image tag that was never pushed, instead of leaving
pods waiting for an image. `make k8s-preview` shows what `k8s-up` would change.

After that, CD redeploys on every green push to `main`
([`testing.md`](testing.md#cd)): build the images at the commit, `k8s.sh up`, `k8s.sh smoke`,
`k8s.sh status`. Normally only the image tag of the four Deployments changes (a rolling
update), plus a new migration Job when `db/` changed. The first CD deploy to
GKE ran on 15 December 2026 ([run](https://github.com/raadhayp/ac215_Reminisce/actions/runs/49628608372)); earlier ones were run from a laptop with the
same commands.

### HTTPS

The project has no domain, so the URL is `https://<ip>.sslip.io` (sslip.io answers that name
with the IP inside it) on a global static IP, which keeps the URL the same across redeploys.
`pulumi config set domain app.example.org` uses a real domain instead (point its A record at
the IP). HTTPS is needed beyond privacy: the session cookie is `Secure`, and browsers allow the
microphone (voice notes) only on secure pages. HTTP redirects to HTTPS.

The Google-managed certificate becomes active **15-60 minutes after the first deploy**. Until
then `make k8s-status` shows its status as `Provisioning`, and `make k8s-smoke` tests through a
`kubectl port-forward` to the frontend Service instead of the public URL.

### Scaling

The node pool autoscales between 1 and 3 nodes; replicas are set per Deployment
(`replicas` in the stack config) or by hand with `kubectl scale`. `make k8s-scale-demo` scales
api-service to `REPLICAS` (default 6) and back to 1, and records it in
[`examples/k8s_scaling.log`](examples/k8s_scaling.log). The recorded run (10 Dec 2026): with
one node, 2 of 6 replicas started and 4 stayed `Pending`; the cluster autoscaler added two nodes
and all 6 were ready; after scaling back to 1, it removed the two idle nodes (checked about
2.5 hours later, back to one node).

### Costs

What bills while the cluster exists, whether or not anyone uses it: the nodes (1 to 3
`e2-standard-2` VMs and their disks), the external Application Load Balancer and its static IP,
and Cloud SQL (shared with Cloud Run). The GKE free tier covers the management fee of one zonal
cluster. Unlike Cloud Run, nothing scales to zero: to stop the GKE costs, run `make k8s-down`.
Check current prices in the Cloud Billing catalog before leaving it running.

### GKE commands

```bash
make k8s-preview        # what k8s-up would change
make k8s-up             # deploy IMAGE_TAG (default: HEAD's images)
make k8s-status         # nodes, pods, deployments, services, URL
make k8s-smoke          # curl the public URL (fails on any error)
make k8s-scale-demo     # REPLICAS=6: scale api-service up and back, log to docs/examples/
make k8s-down           # pulumi destroy: cluster, node pool, static IP, everything on it (asks first)
```

`make k8s-down` releases the static IP, so the next `make k8s-up` gets a new URL and waits for a
new certificate. `make cloud-teardown` now runs it first (with `YES=1`), then deletes the Cloud
Run resources and the rest ([below](#cloud-run-commands)).

## Identity and secrets

| Service account | Used by | Permissions |
|---|---|---|
| `reminisce-run` | every Cloud Run service and job; every GKE pod (Workload Identity) | Cloud SQL client; log and metric writer; read-only on our bucket, and only on `runtime/` and `models/` (an IAM condition; the DVC remote and pipeline inputs are out of reach); `legacyBucketReader` on the bucket so Cloud Storage FUSE can list it (bucket metadata and object names, not contents); secret accessor on `db-password` and `wandb-api-key`. M5 (`gke_setup.sh`): object user on `uploads/` only, where the GKE app stores new uploads; and the Pulumi program lets the Kubernetes service account `reminisce/reminisce` act as it (`workloadIdentityUser` for `<project>.svc.id.goog[reminisce/reminisce]`) |
| `reminisce-gke-node` (M5) | the GKE nodes (`gke_setup.sh`) | Google's minimal set for nodes (log writer, metric writer, monitoring viewer, resource metadata writer, autoscaling metrics writer) and Artifact Registry reader on our repository. Used instead of the default Compute Engine account, which has Editor on the project |
| `reminisce-train` | Vertex AI jobs and pipelines | Vertex AI user; log writer; object admin on the **whole** bucket, DVC remote included (`iam_train.sh`); `legacyBucketReader`; secret accessor on `wandb-api-key` |
| `reminisce-deploy` | GitHub Actions CD and retraining (`cicd.sh`, `gke_setup.sh`) | Cloud Run admin; Artifact Registry writer on our repository; act as `reminisce-run`; object user on our bucket, only on `runtime/db/` (migrations) and `models/recall/` (the production pointer), by an IAM condition, so CD cannot read the DVC remote; `legacyBucketReader` on the bucket, because `gcloud storage cp` into a folder lists the bucket first (object names and bucket metadata only, no contents). M5, for `pulumi up` (`gke_setup.sh`): Kubernetes Engine admin and compute public-IP admin on the project; act as `reminisce-gke-node`; service account admin on `reminisce-run` (to manage its Workload Identity binding); secret accessor on `db-password` and `pulumi-passphrase`; object user on `pulumi/` only (the state). M5, for `retrain.yml` (`cicd.sh`): Vertex AI user; act as `reminisce-train`; object viewer on `datasets/sim-inputs/` only |

Project-level roles are granted once by `gke_setup.sh` and `cicd.sh`, never by the Pulumi
program, so CD cannot grant itself new roles.

Secrets live only in Secret Manager: `db-password` (random, generated by `make gcp-bootstrap`,
never printed), `wandb-api-key`, and `pulumi-passphrase` (random, generated by
`make k8s-setup`, never printed; encrypts the Pulumi state). Cloud Run injects `db-password`
and `wandb-api-key` as environment variables at start; on GKE the Pulumi program copies
`db-password` into a Kubernetes Secret in the namespace. recall-service gets `wandb-api-key`
only on Cloud Run when it loads the model from the W&B registry (empty `MODEL_URI` after
deploy); when it serves a `gs://` model folder, the deploy removes the secret. No key file
exists in the cloud: services get credentials from their service account.

## Model served in the cloud

`recall-service` loads `MODEL_URI`. On GKE, `pulumi up` reads
`gs://<bucket>/models/recall/production.json`, which the pipeline's register step writes when a
model passes the evaluation gate, and pins the model folder it names (`pulumi config set
modelUri gs://...` overrides it). On Cloud Run, if `MODEL_URI` is empty in `config.env` (the
default), `make deploy` reads the same pointer. At the end of Milestone 4 it named
`gs://reminisce-dvc-rmz/models/recall/mlp-sim-8567dcad-4da811-kn9ivuvw/`, W&B `recall-mlp:v39`,
promoted by pipeline run `reminisce-recall-20261201235735` (in M3 it was the logistic model,
`recall-logistic:v18`). A promotion takes effect on the next deploy: `make k8s-up` (the
retrain workflow starts CD for that), or `make deploy STEP=services` on Cloud Run. If neither
`MODEL_URI` nor the pointer is set, recall-service loads the W&B Model Registry `production`
alias at startup. `GET /model` reports the version, W&B run, registry alias and data version.

## Cloud Run deployment — fallback

The Milestone 3-4 deployment. It is **manual and not updated by CD**: it runs whatever was last
deployed to it (the end of Milestone 4 unless someone redeployed it since). Both deployments
use the same Cloud SQL database. Builds from before Milestone 5 have no access control, so they
would show a private family created through the GKE app to anyone: before private families
exist in the cloud, either redeploy Cloud Run at the current commit (`make deploy STEP=build`,
then `STEP=services`) or turn its services off (`gcloud run services delete frontend
api-service --region us-east1`).

### What runs where

| Local (docker compose) | Cloud | Name |
|---|---|---|
| postgres (pgvector/pgvector:0.8.7-pg17) | Cloud SQL Postgres 17, `db-f1-micro`, Enterprise edition, 10 GB HDD, no backups | `reminisce-pg` |
| `db/init.sql` mounted into postgres | Cloud Run Job running the same pgvector image's `psql` | `db-init` |
| data-collector (one-shot) | Cloud Run Job | `data-collector` |
| data-processor (startup batch, then serves) | Cloud Run Job with `PROCESSOR_MODE=batch`, and a Cloud Run service | `data-processor-batch`, `data-processor` |
| recall-service | Cloud Run service | `recall-service` |
| api-service | Cloud Run service | `api-service` |
| frontend (nginx) | Cloud Run service | `frontend` |

Cloud SQL and the `data-collector` / `data-processor-batch` ingestion are shared: the GKE
deployment reads the database the Cloud Run jobs filled and has no ingestion job of its own.

### How the code stays the same

- **Database**: Cloud Run's Cloud SQL connector exposes a unix socket at `/cloudsql/<connection>`.
  Setting `POSTGRES_HOST` to that directory is all psycopg needs.
- **Data**: Cloud Run mounts `gs://reminisce-dvc-rmz/runtime/synthetic` and `…/runtime/cache`
  read-only (Cloud Storage FUSE) at `/data/synthetic` and `/data/cache`, the same paths as
  locally. `make deploy` uploads them from `data/synthetic/` (seed + generated `v2`) and
  `data/cache/{synthetic,generated}/`.
- **Ports**: each service already reads its port from the environment (`API_PORT`,
  `RECALL_PORT`, `PROCESSOR_PORT`); the deploy sets them to 8080.
- **Logs**: `LOG_DIR=/tmp/logs`; stdout goes to Cloud Logging ([`monitoring.md`](monitoring.md)).
- **Frontend**: nginx proxies `/api/` to the api-service's HTTPS URL. It sends the upstream's own
  host name as `Host` and as TLS SNI, which Cloud Run needs to route the request.
- **Embedding model**: baked into the api-service and data-processor images at build time, so a
  cold start never downloads it.

### Data and access

These apply to both deployments.

- **Synthetic only.** The cloud loads the 3 seed families and the 30 generated `v2` families
  (`SYNTHETIC_SETS=seed,generated`). Real families (team pilot and the 10-person pilot) are not
  uploaded and not mounted: `REAL_IN_CLOUD=false`. Setting it to `true` in `config.env` uploads
  `data/raw/real` to the private bucket and mounts it on Cloud Run; we have not done that and do
  not plan to.
- **Ground truth is never uploaded to the runtime folder and never mounted.**
- **Mock models, except Ask on GKE.** `MOCK_MODELS=true`: the cloud replays recorded responses.
  On GKE, api-service alone gets `MOCK_MODELS=false` and an OpenAI key, so Ask can answer any
  question. It replays a recorded answer when there is one and makes at most
  `PUBLIC_DEMO_CHAT_DAILY_LIMIT` calls a day (Pulumi config `chatDailyLimit`, 200 in `prod`; 0
  turns it off and needs no key). nginx also limits each visitor to 20 questions a minute. The key is the Secret Manager secret `openai-api-key`, which
  Pulumi copies into a Kubernetes Secret at deploy time, like `db-password`; CD's service account
  needs `secretAccessor` on it (`make k8s-setup` grants it if the secret exists). A new key
  version reaches the pods at the next deploy followed by a restart of api-service.
- **Public for the teaching staff.** On Cloud Run, `frontend`, `api-service` and
  `recall-service` allow unauthenticated requests and `data-processor` requires authentication.
  On GKE only the frontend is public; the API is reached through its `/api/` proxy. Only
  synthetic data is exposed.
- **Public demo mode** (`PUBLIC_DEMO=true`): photo uploads and duplicate-candidate decisions
  return 403, so strangers cannot write data into the cloud database. Sessions stay enabled,
  because the adaptive demo needs them and they only touch synthetic families. From Milestone 5,
  members of a private family may also write to that family (not upload photos).
- **Cost caps**: every Cloud Run service has `--max-instances 2` and scales to zero, except
  while `make demo-warm` keeps one instance of three services
  ([below](#demo-mode-no-cold-starts)).

### Cloud Run commands

First time (about 20 minutes, most of it Cloud SQL creation and image builds):

```bash
make gcp-bootstrap    # APIs, Artifact Registry, service accounts, secrets
make gcp-db           # Cloud SQL instance, database, user, schema (db-init job)
make deploy           # build + push images, upload data, deploy jobs, ingest, deploy services
make gcp-monitoring   # log-based metrics, dashboard, alert
make smoke-cloud      # curl the deployed services
```

Redeploy after a code change:

```bash
make deploy                       # everything (images are tagged with the git commit)
make deploy STEP=build            # only build and push images
make deploy STEP=migrate          # apply db/migrations/*.sql (the db-init job)
make deploy STEP=services         # only redeploy the four services
make deploy STEP=jobs && make deploy STEP=ingest   # re-run ingestion
```

Pause, resume and tear down:

```bash
make cloud-pause      # stop Cloud SQL; pages load but API calls fail until resumed
make cloud-resume
make cloud-teardown   # delete everything except the bucket, GKE included (asks first)
```

Cloud SQL is shared, so `make cloud-pause` takes the GKE app down too (its pods fail their
health checks and leave the load balancer until Cloud SQL is back). It does not stop the GKE
costs: the nodes and the load balancer keep billing until `make k8s-down`. On Cloud Run alone,
Cloud SQL was the only resource that cost money while idle.

### Demo mode: no cold starts

Scaled to zero, the first request after a quiet period waits for a cold start (several
seconds). Before a demo or grading:

```bash
make demo-warm    # min-instances=1 on frontend, api-service, recall-service
make demo-cold    # back to 0 afterwards
```

`make deploy` reads each service's current min-instances and deploys with the same value, so a
redeploy keeps the warm setting. (Without the flag, `gcloud run deploy` would reset it to 0.)
GKE has no cold starts: its pods run all the time.

Cost of `demo-warm` while idle, from the Cloud Billing catalog for us-east1 (request-based
billing, min-instance idle rate $0.0000025 per vCPU-second and per GiB-second, so $0.216 per
vCPU-day and per GiB-day):

| Service | Size | Idle cost per day |
|---|---|---|
| frontend | 1 vCPU, 0.5 GiB | $0.32 |
| api-service | 1 vCPU, 2 GiB | $0.65 |
| recall-service | 1 vCPU, 1 GiB | $0.43 |
| **Total** | | **about $1.40/day** |

Requests while warm are billed at the normal active rate (pennies at grading traffic). Cloud
SQL is separate (about $0.30/day while running; `make cloud-pause` stops it).

### Incident: the first M4 cloud deploy (2 Dec 2026)

What happened: `make deploy` ran the existing `db-init` job, which was still the M3 version
(no migration loop), so the M4 tables (`fact_reviews`, `media_flags`, ...) were never created.
The ingest that followed failed on 2,992 of 3,373 uploads; the error chart in
[`m4_cloud_monitoring.png`](screenshots/m4_cloud_monitoring.png) shows the spike. The smoke
test passed because it did not touch the M4 tables.

Fixes (`448e88a`, `0ddff02`):
- `deploy.sh migrate` redeploys the `db-init` job from the current script before running it,
  so the job can no longer go stale. (On GKE the migration Job is rebuilt from the SQL on
  every `pulumi up`.)
- The smoke tests read the review queue and media flags, so a missing migration fails a deploy
  (`smoke.sh` and `k8s.sh smoke`).
- The failed uploads were set back to `pending` and reprocessed by `data-processor-batch`
  (each upload runs in one transaction, so a failure leaves nothing to duplicate): 3,373 done,
  0 failed.
- The processor service no longer drains the backlog before it listens on Cloud Run
  (`STARTUP_BATCH=false`): with 3,000 pending uploads its startup probe timed out and one CD
  run failed. The batch job does that work.

### Deployed URLs

| Service | URL | Access |
|---|---|---|
| frontend | https://frontend-xrfclq4icq-ue.a.run.app | private since Dec 15, 2026 (was public) |
| api-service | https://api-service-xrfclq4icq-ue.a.run.app (OpenAPI at `/docs`) | private since Dec 15, 2026 (was public) |
| recall-service | https://recall-service-xrfclq4icq-ue.a.run.app | private since Dec 15, 2026 (was public) |
| data-processor | https://data-processor-xrfclq4icq-ue.a.run.app | IAM only (403 without a token) |

Verified with `make smoke-cloud` on 12 November 2026:

- recall-service `/health`, `/model` and `/predict` answer.
- api-service `/health` reports the database ok.
- The adaptive next-cue for `fam-russo` answers with `policy: adaptive` and the model version.
- The frontend serves 33 synthetic families through its `/api` proxy.
- An upload through the frontend returns 403 (public demo mode).

Public access to the three public services was removed on 15 December 2026 (the `allUsers`
`roles/run.invoker` binding), because they run Milestone 4 code without access control on the
database GKE uses. They now return 403.

The GKE URL is https://34-117-222-47.sslip.io (also printed by `make k8s-up` and `make k8s-status`).
