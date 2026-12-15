# Reminisce

Reminisce is a memory companion for brain health. Family members upload photos and voice notes about shared memories, and Reminisce turns them into a family-verified memory graph: who was there, where, when, and what happened. What relatives said is kept strictly apart from what models guess. A companion runs recall sessions with the person, where a learned recall model picks which memory to cue next; the family and a caregiver see how practice is going, plan the next session, and ask questions that are answered only from the family's memories, with citations. Healthy people are our baseline and first real data. Early cognitive decline, including young-onset Alzheimer's, is the motivation. Reminisce is not a medical device and makes no diagnosis.

**Current state (end of Milestone 5):**
- **The app:** eight views for family contributors, session companions and caregivers, on the memory graph and recall model from Milestones 2–3, now with accounts and private families. It runs locally with one command and no credentials.
- **Deployment:** a Pulumi program deploys it to Kubernetes (GKE) behind HTTPS; CD and automated, gated retraining are configured in GitHub Actions but have not run on GitHub yet. The cloud copy is offline since Dec 15 ([Live deployment](#live-deployment)).
- **Tests:** 509 Python tests in 9 services plus 14 for the Pulumi program, 138 frontend tests, 24 browser tests and 6 HTTP system tests; every Python suite is gated at 80% line coverage.

Harvard AC215 (Productionizing AI) · Milestone 5 · LLM track (RAG pipeline + grounded chat) · Raadhay Patel & Zani Xu · Branch `milestone5`, submitted as `main`

**Start here:** the application design document, [`docs/design.md`](docs/design.md) (architecture, data flow, sequence diagrams, API contract, data, model selection, evaluation, code organization). Milestone 5 decisions: [`docs/decisions_m5.md`](docs/decisions_m5.md).

---

## Milestone 5 at a glance

- **Kubernetes on GKE, written in Pulumi** (Python): a zonal cluster with an autoscaling node pool (1–3 nodes), the four app services as Deployments, HTTPS through an Ingress with a Google-managed certificate: [Deploying to Kubernetes](#deploying-to-kubernetes-gke), [`src/deployment/pulumi/`](src/deployment/pulumi/README.md).
- **Scaling, recorded**: `kubectl scale` to 6 api-service replicas left 4 pods Pending on one node; the cluster autoscaler added 2 nodes, all 6 ran; scaling back to 1 let it remove the idle nodes: [`docs/examples/k8s_scaling.log`](docs/examples/k8s_scaling.log).
- **CD to Kubernetes** (configured; not yet run on GitHub): after CI passes on a push to `main`, `cd.yml` builds the images at that commit, runs `pulumi up` (a rolling update) and smoke-tests the public URL: [CI/CD and automated retraining](#cicd-and-automated-retraining).
- **Automated retraining** (configured; not yet run on GitHub): `retrain.yml` runs the Vertex AI pipeline when the model code or the versioned data changes on `main`; only a model that passes the register gate is promoted, and a promotion starts CD: [Retraining and the gate](#retraining-and-the-gate).
- **80% line coverage on every Python suite** (was 50%), enforced in CI, plus a test suite for the Pulumi program and an 80% gate on the frontend: [Testing](#testing).
- **Pre-commit hooks**: ruff, ESLint, related Vitest tests, the unit tests of touched services, and safety checks (`make hooks`): [Pre-commit hooks](#pre-commit-hooks).
- **Login and private families**: accounts, server-side sessions, families only their members can see, and members added by e-mail; the sample families stay readable by anyone: [Accounts and private families](#accounts-and-private-families).

CD to GKE and the retraining workflow are configured, and the scripts they call have been run from a laptop, but the workflows have not run on GitHub yet: see [Known issues](#known-issues-and-limitations).

## Why it's built this way

Each choice below starts from a constraint of the problem; the linked page has the full reasoning and the numbers.

- **Real memories of people with cognitive decline are out of reach, so the training data is synthetic.** They are private, health-adjacent photos and voices of whole families, we have no clinical partner or IRB approval, and recall data needs weeks between sessions. So code plans every fact of a synthetic family (v3: 299 families, text by three LLM providers), each simulated person gets a hidden memory strength and forgetting rule, and a simulator turns that into 403,264 cues from 332 people to train and test the recall model. Real data (a 10-person pilot) is a sanity check only, versioned with DVC in a private bucket, never in git or in the deployed app. [`docs/design.md` §8–9](docs/design.md#8-why-the-data-is-hard-to-get), [`docs/synthetic_data.md`](docs/synthetic_data.md).
- **Healthy adults are the baseline and the first real data.** They are the people we can ethically recruit now, and a tool for early decline needs to know what normal recall looks like. The simulator covers healthy, mild-decline and moderate-decline profiles. The pilot follow-up shows why the baseline matters: all 50 cues were recalled unaided after 18–21 days, while the served model of the time predicted 0.51 and the simulator 0.44. [`docs/design.md` §1](docs/design.md#1-problem-and-one-story), [follow-up results](docs/collection/followup_results.md#results).
- **There is no clinical score to optimise, so we built our own measures of recall.** A per-session report card (recall credit by hint level, hint cost, resonance, latency, coverage, a composite) is computed by one function, `reminisce_common/scoring.py`, for simulated sessions and for real ones in the Progress view. Model quality is measured on held-out families against the simulator's own ceiling, and policies are compared on the same simulated people with bootstrap CIs. Per-memory targets were written down before the v3 results. [`docs/evaluation_plan.md`](docs/evaluation_plan.md), [`docs/design.md` §11](docs/design.md#11-evaluation).
- **Models guess, families know, so the two are stored apart.** Transcripts, photo descriptions and extractions are stored as unverified facts with their source; a database constraint makes a fact verified only if a family member supplied it, review adds a verified copy credited to that person, and conflicts are flagged, never resolved automatically. Session hints use only verified, undisputed facts, and the memory text Ask retrieves labels every model-written part as unverified ([screenshot](docs/screenshots/m5_memories_unverified_desktop.png)). [`docs/architecture.md`](docs/architecture.md#provenance-rules-the-core-safety-principle).
- **Models are chosen by rules written before the results.** The recall model is the lowest validation log-loss with ECE ≤ 0.05, the simpler family wins within 0.005, and it must beat the per-memory baseline: that picked logistic regression on v2 and an MLP on 10× the data. The same rule is the deploy gate. Perception models were picked for what they return: word timestamps from Whisper (pauses, speech rate), structured JSON with a claimed source per field from `gpt-6.1-terra`, and a small local embedding model (no GPU, no cost). [`docs/model_selection.md`](docs/model_selection.md), [`docs/design.md` §4 and §10](docs/design.md#4-technical-architecture).
- **Deploys must be repeatable by two students and by a robot.** One Pulumi program in Python creates the GKE cluster and every Kubernetes object, run the same way from a laptop (`make k8s-up`) and from CD, with its state in our bucket. Images are tagged with the commit, and the cloud signs in with Workload Identity (no key files). GKE Standard was chosen so node autoscaling is visible. [`docs/decisions_m5.md`](docs/decisions_m5.md#kubernetes-deployment), [`docs/examples/k8s_scaling.log`](docs/examples/k8s_scaling.log).
- **Graders may not have an API key, so mock mode is the default.** Every model call goes through one adapter that, with `MOCK_MODELS=true`, replays real responses recorded once (keyed by a content hash, in `data/cache/`). `make setup && make run`, CI and the cloud demo all run with no key and still show real Whisper and `gpt-6.1-terra` outputs. [`docs/design.md` §4 Patterns](docs/design.md#patterns), [Quick start](#quick-start-no-api-key-needed).

How the technologies fit together, layer by layer: [`docs/design.md` §4](docs/design.md#technologies-and-why).

## Milestone 5 requirements checklist

Every item in the Milestone 5 spec and every request from our TF (meeting of 12/04), and where it is.

| Requirement | Source | How we met it | Where |
|---|---|---|---|
| Deploy the application to a Kubernetes cluster | spec, objective 1 | GKE Standard cluster `reminisce` (us-east1-b): frontend, api-service, recall-service and data-processor as Deployments, schema migrations as a Job, Cloud SQL through the Auth Proxy | [Deploying to Kubernetes](#deploying-to-kubernetes-gke), [`src/deployment/pulumi/`](src/deployment/pulumi/README.md) |
| Infrastructure as code with Pulumi | TF, 12/04 | one Pulumi program creates the cluster, node pool, workloads, static IP, Ingress and certificate; state in our bucket, passphrase in Secret Manager | [`src/deployment/pulumi/`](src/deployment/pulumi/README.md) |
| Demonstrate scaling up and down; document the commands; logs | spec, objective 1; TF, 12/04 | `make k8s-scale-demo` (the `kubectl scale` commands below); 1 node → 3 nodes for 6 replicas → back to 1 node | [Scaling demo](#scaling-demo), [`docs/examples/k8s_scaling.log`](docs/examples/k8s_scaling.log) |
| CI/CD with GitHub Actions | spec, objective 2 | `ci.yml`, `cd.yml`, `retrain.yml` | [CI/CD and automated retraining](#cicd-and-automated-retraining) |
| Unit tests across every container | spec | 9 Python services and the Pulumi program (pytest), the frontend (Vitest), every push and PR | [Testing](#testing) |
| Integration tests across the exposed API on every pull request | spec | API routes through `TestClient` against Postgres + pgvector; HTTP system tests and Playwright against the full compose stack | [`.github/workflows/ci.yml`](.github/workflows/ci.yml), [`docs/testing.md`](docs/testing.md) |
| Deploy to the Kubernetes cluster on merge to `main` | spec; TF, 12/04 | `cd.yml`: after CI passes on a push to `main`, build images, `pulumi up`, smoke test (configured; not yet run on GitHub) | [CD to GKE](#cd-to-gke) |
| Coverage of at least 70% (API and backend); document what lacks tests | spec | `--cov-fail-under=80` per Python suite in CI; 89–99% measured | [Testing](#testing), [`docs/testing.md`](docs/testing.md) |
| Coverage above 80% on every component | TF, 12/04 | every Python suite 89–99%, Pulumi program 90%, frontend 97.1% (gated at 80%) | [Testing](#testing) |
| Pre-commit hooks for unit tests and linting | TF, 12/04 | `.pre-commit-config.yaml`, installed with `make hooks` | [Pre-commit hooks](#pre-commit-hooks) |
| ML workflow: preprocessing, training and evaluation in the pipeline | spec, objective 3 | Vertex AI pipeline `simulate → featurize → train → evaluate → register` (since M3) | [ML workflows](#ml-workflows) |
| Automated retraining and deployment on new data or code | spec | `retrain.yml` on changes to the trainer, simulator, features, scoring, pipeline or `data/**/*.dvc`; a promotion starts `cd.yml` (configured; not yet run on GitHub) | [Retraining and the gate](#retraining-and-the-gate) |
| Only models meeting thresholds are deployed; document metrics and thresholds | spec | the register gate: beat the per-memory baseline on validation AUC, ECE ≤ 0.05, beat production's log-loss on the same rows | [Retraining and the gate](#retraining-and-the-gate), [`docs/model_selection.md`](docs/model_selection.md) |
| README: prerequisites, setup, deployment, usage and examples, known issues | spec, deliverable 1 | this file | [Quick start](#quick-start-no-api-key-needed), [Deploying to Kubernetes](#deploying-to-kubernetes-gke), [Usage](#usage), [Known issues](#known-issues-and-limitations) |
| App hosted on GCP at a public URL (showcase) | spec, deliverable 5 | GKE behind a global static IP, so the URL (and a QR code) stays the same across deploys; Cloud Run as a fallback. Offline since Dec 15: a Google Cloud billing problem suspended the project (see Live deployment) | [Live deployment](#live-deployment) |
| Login and real families (narrative) | TF, 12/04 | accounts, private families, members by e-mail; cloud uploads off on the public demo by design | [Accounts and private families](#accounts-and-private-families) |
| Model guesses stay distinct from confirmed facts; DB state, side effects and the search index tested | TF, M4 Q&A | nine invariants, each with where it is enforced and the test that proves it | [`docs/data_integrity.md`](docs/data_integrity.md) |
| Drift monitoring and recall calibration | TF, 12/04: not required | not done in M5; listed under known issues and next steps | [Known issues](#known-issues-and-limitations) |

---

## Live deployment

| Deployment | URL | Updated by |
|---|---|---|
| GKE (primary, Milestone 5): app, with the API under `/api` | offline since Dec 15 (Google Cloud billing problem; see below) | `make k8s-up` (Pulumi); CD after CI on `main` once Actions runs |
| Cloud Run (fallback, Milestones 3–4): app | https://frontend-xrfclq4icq-ue.a.run.app (offline since Dec 15) | `make deploy` by hand only |
| Cloud Run: API (OpenAPI docs at `/docs`) | https://api-service-xrfclq4icq-ue.a.run.app (offline since Dec 15) | `make deploy` |
| Cloud Run: recall-service | https://recall-service-xrfclq4icq-ue.a.run.app (offline since Dec 15) | `make deploy` |

- **GKE status.** The cluster was created and deployed with the Pulumi program from a laptop (`make deploy STEP=build`, `make k8s-up`); CD to GKE is configured but has not run on GitHub ([Known issues](#known-issues-and-limitations)). Since Dec 15 the whole cloud deployment is offline: a Google Cloud billing problem suspended the project (Cloud SQL shows `SUSPENDED`, the cluster is unreachable, Cloud Run returns errors), so there is no live URL to list. Locally, `make run` runs the same containers. Evidence that it ran: the recorded scaling run in [`docs/examples/k8s_scaling.log`](docs/examples/k8s_scaling.log) (2026-12-10, cluster `reminisce`, us-east1-b) and the setup in [`docs/deployment.md`](docs/deployment.md#kubernetes-gke-deployment--primary-from-milestone-5). `make k8s-up` recreates it in about 10 minutes.
- **GKE URL, when the cluster is up.** The app is at `https://<static-ip>.sslip.io`; `make k8s-status` prints it with the certificate's status. The IP is a reserved global address, so the URL stays the same across deploys while the address is kept.
- **What is public.** Only synthetic data is in the cloud. Anyone can read the sample families and create an account and a private family; uploads are off on the public demo (`PUBLIC_DEMO_UPLOADS` is not set), so no one can store photos of real people there.
- **Both deployments share** the Cloud SQL database and the bucket. The database is paused between grading sessions with `make cloud-pause`; if a page loads but shows no families, it is paused.
- **Mock mode in the cloud.** Ask replays recorded answers for the suggested questions and gives the template answer for anything else.
- **The Cloud Run services** run the code of their last `make deploy` (Milestone 4 unless redeployed); CD no longer updates them. Full guide: [`docs/deployment.md`](docs/deployment.md).

## Quick start (no API key needed)

Prerequisites: Docker Desktop (running), `make` and `git`. [uv](https://docs.astral.sh/uv/) is needed only to run the tests and tools on your machine, and Node 22 for the frontend tests; `make run` needs only Docker.

```bash
make setup     # creates .env from .env.example (mock mode) and checks your tools
make run       # builds and starts all services; the first build takes a few minutes
open http://localhost:3000   # in a second terminal: make run stays in the foreground
```

`make run` is the whole pipeline in one command. It ingests the 3 seed families (24 memories, 25 photos, 12 voice notes), builds the memory graph and embeddings, then serves the app, with recall-service serving a small committed copy of the selected model. Mock mode replays real model outputs recorded in `data/cache/synthetic/`, so you see actual Whisper and gpt-6.1-terra results without a key.

| Command | What it does |
|---|---|
| `make test` | pytest for every Python service and the Pulumi program (models mocked, Postgres in Docker) |
| `make test-frontend` | Vitest unit tests with coverage (frontend; fails below 80% of lines) |
| `make test-e2e` / `make test-system` | browser tests (Playwright, desktop + phone) / HTTP system tests against the running app |
| `make lint` | ruff (Python), ESLint (frontend) and a check that every relative link in the docs resolves |
| `make hooks` | install the pre-commit hooks ([Pre-commit hooks](#pre-commit-hooks)) |
| `make demo` | one retrieval per family, saved to `docs/examples/retrieval_example.json` |
| `make export-sample` | one processed photo + voice note, saved to `docs/examples/sample_ingestion/` |
| `make synth CONFIG=configs/synthetic/ci.yaml` | generate a dataset (mock mode: no key, a few seconds); `v2.yaml` for 30 families, `v3.yaml` for 300 |
| `make synth-estimate CONFIG=configs/synthetic/v3.yaml` | cost estimate for a real-writer run, no API call |
| `make synth-validate` / `make synth-push` | re-check a generated dataset / `dvc add` + `dvc push` it and record it as the next training input |
| `SYNTHETIC_SETS=seed,generated make run` | run the app on the seed families plus every generated dataset on disk |
| `make e2e-generated` | generate the ci dataset, ingest it with the real containers, check the API serves it |
| `make repro-check` | ingest the seed set twice from scratch (separate database on port 5434); fail on any drift |
| `make calibrate DATASET=v2` | event-match threshold precision/recall on a generated dataset's labeled pairs |
| `make intake ARGS="status"` | real-memory intake CLI (see [`docs/real_data_protocol.md`](docs/real_data_protocol.md)) |
| `make data-pull` / `make data-push` | DVC pull / push every tracked dataset (needs GCS credentials) |
| `make logs` / `make down` / `make clean` | follow logs / stop / stop and delete the database |

The app is at http://localhost:3000 and the API at http://localhost:8000 (OpenAPI docs at http://localhost:8000/docs). On Linux the containers run as uid 1000; if your user has another uid, run `sudo chown -R 1000:1000 data/uploads logs` once before `make run` (CI does the same).

![Ask: the frontend sends a question to the API, which answers from retrieved memories with citations](docs/screenshots/m4_ask_citation_desktop.png) Deployment commands are in [Deploying to Kubernetes](#deploying-to-kubernetes-gke); the follow-up, v3 and E3 commands in [Milestone 4 how-tos](#milestone-4-how-tos); training, pipeline and Cloud Run commands in [MLOps how-tos](#mlops-how-tos).

### With a real OpenAI key

```bash
# in .env: MOCK_MODELS=false and OPENAI_API_KEY=sk-...
make clean && make run     # every model call is real and recorded to data/cache/
make warm-cache            # or: re-ingest once with real models, then return to mock mode
make synthetic-media       # missing photos and voices for the seed families; skips existing files
```

### Environment and containers

Each service runs in its own container. The Python services (including the synthetic-generator) each have their own `Dockerfile`, `pyproject.toml` and committed `uv.lock` (the frontend pins its packages with `package-lock.json`; the Pulumi program has its own `pyproject.toml` and `uv.lock`), so dependencies are pinned per service and builds are reproducible on any machine. The Python Dockerfiles share one pattern: Python 3.12 slim base, the `uv` binary copied from a pinned image, `uv sync --frozen --no-dev`, and a non-root user.

```bash
docker compose build                    # build every image
docker compose build data-processor     # build one image
docker compose up -d postgres           # just the database
docker compose up api-service           # the API plus the services it depends on
cd src/api-service && uv sync           # local virtual environment for one service
```

---

## Usage

In the app (http://localhost:3000 locally, or the GKE URL): pick a family with the family switch. **Family** has Upload, Review, Memories, Ask and Search; **Sessions** has Session, Progress and Schedule. The three sample families are readable without an account. **Sign in** (in the header) creates an account; from the account sheet you create a private family and, as its owner, add members by e-mail ([sign in](docs/screenshots/m5_signin_desktop.png), [account sheet](docs/screenshots/m5_account_desktop.png)). Each view is described in [`docs/design.md` §2](docs/design.md#2-users-and-primary-flows).

### Accounts and private families

| Route | What it does |
|---|---|
| `POST /auth/signup` | create an account (`email`, `password` of 8+ characters, `display_name`) and sign in |
| `POST /auth/login` / `POST /auth/logout` | sign in / out; the same 401 for an unknown e-mail and a wrong password |
| `GET /auth/me` | the signed-in account and its families (`null` when signed out) |
| `POST /families` | create a private family (`name`, `focal_person`); the caller becomes its owner |
| `POST /families/{id}/members` | owner only: add an existing account by e-mail; 202 whether or not the e-mail has an account |

```bash
API=http://localhost:8000
curl -s -c jar -X POST $API/auth/signup -H 'Content-Type: application/json' \
  -d '{"email": "ana@example.com", "password": "a long passphrase", "display_name": "Ana"}'
curl -s -c jar -X POST $API/auth/login -H 'Content-Type: application/json' \
  -d '{"email": "ana@example.com", "password": "a long passphrase"}'
curl -s -b jar $API/auth/me                                  # account + its families
curl -s -b jar -X POST $API/families -H 'Content-Type: application/json' \
  -d '{"name": "The Silvas", "focal_person": "Grandma Rosa"}'   # -> {"id": "fam-the-silvas-…", "role": "owner"}
curl -s -b jar -X POST $API/families/<id>/members -H 'Content-Type: application/json' \
  -d '{"email": "ben@example.com"}'                         # 202
curl -s $API/families/<id>/memories                         # 404 without the cookie: private
curl -s -b jar -X POST $API/auth/logout
```

- **Passwords** are hashed with scrypt and a random salt; the password itself is never stored.
- **Sessions** are server-side: the browser holds a random token in an HttpOnly, SameSite=Lax cookie, and only its SHA-256 is stored. Over HTTPS the cookie is `Secure` with the `__Host-` prefix.
- **Writes** from a browser must come from the same origin (an `Origin` check); requests without `Origin`, such as curl, are allowed.
- **Throttling**: 10 failed logins for one e-mail in 15 minutes give 429 until the window has passed.
- **Visibility**: demo families (`is_private` false) are readable by anyone and read-only on the public demo; a private family is visible only to its members, and anyone else gets 404, as for a family that does not exist.
- Schema: [`db/migrations/m5.sql`](db/migrations/m5.sql); code: [`src/api-service/auth.py`](src/api-service/auth.py), [`src/api-service/deps.py`](src/api-service/deps.py), [`src/frontend/src/components/AccountMenu.jsx`](src/frontend/src/components/AccountMenu.jsx).

Recall, sessions, Ask, progress and schedule from the command line: [API](#api).

---

## Deploying to Kubernetes (GKE)

The same four images that ran on Cloud Run run on a GKE cluster, created and updated by one Pulumi program in [`src/deployment/pulumi/`](src/deployment/pulumi/README.md). Scripts: [`src/deployment/scripts/k8s.sh`](src/deployment/scripts/k8s.sh) and [`gke_setup.sh`](src/deployment/scripts/gke_setup.sh).

```
https://<static-ip>.sslip.io  (global static IP, GKE Ingress, Google-managed certificate, HTTP -> HTTPS)
  -> frontend (nginx) -> api-service -> recall-service
                                     \-> data-processor
  api-service, data-processor, db-migrate Job -> Cloud SQL (Auth Proxy sidecar on 127.0.0.1:5432)
  api-service, data-processor -> gs://<bucket>/runtime/{synthetic,cache} (Cloud Storage FUSE, read-only)
  api-service, data-processor -> gs://<bucket>/uploads/ (uploads by private-family members, when switched on)
```

| Part | What we use |
|---|---|
| Cluster | zonal GKE Standard cluster `reminisce` in us-east1-b |
| Nodes | one node pool, e2-standard-2, cluster autoscaler 1–3 nodes (node-level only: no HorizontalPodAutoscaler; replicas are fixed per Deployment, 1 by default, or set by hand with `kubectl scale`); nodes run as `reminisce-gke-node` (logs, metrics, image pull only) |
| Workloads | frontend, api-service, recall-service, data-processor: a Deployment and a ClusterIP Service each, rolling updates; only the frontend is reachable from outside |
| Database | the Cloud SQL instance from Milestone 3, through Cloud SQL Auth Proxy native sidecars |
| Schema | a migration Job named after the hash of the SQL files, so it runs once per change |
| Identity | Workload Identity: pods act as the `reminisce-run` service account (the same one Cloud Run uses); no key files |
| Pods | non-root, no Linux capabilities, no privilege escalation, RuntimeDefault seccomp |
| Model | recall-service loads the model `models/recall/production.json` points at, read at deploy time |
| Pulumi state | `gs://<bucket>/pulumi`, encrypted with the `pulumi-passphrase` secret in Secret Manager |

### Prerequisites

- Everything in [Serverless deployment](#serverless-deployment): a Google Cloud project with billing, `gcloud` signed in, and `GCP_PROJECT`, `GCP_REGION`, `GCS_BUCKET` in `.env`.
- [Pulumi](https://www.pulumi.com/docs/install/) 3.280.0 (the version CD pins), `kubectl`, and `gke-gcloud-auth-plugin` (`gcloud components install kubectl gke-gcloud-auth-plugin`).
- No Pulumi Cloud account: the state is kept in our bucket.

### One-time setup, in order

```bash
make gcp-bootstrap && make gcp-db   # as before: APIs, service accounts, secrets, Cloud SQL + schema
make deploy                         # as before: images, runtime data in the bucket, ingest (Cloud Run)
make cicd-setup                     # Workload Identity Federation + reminisce-deploy (for CD)
make k8s-setup                      # GKE APIs, the node service account, the Pulumi passphrase, CD roles
make deploy STEP=build              # images tagged with the current commit
make k8s-up                         # pulumi up: cluster, node pool, workloads, IP, Ingress, certificate
make k8s-status                     # nodes, pods, services and the public URL
```

The first `make k8s-up` creates the cluster and takes several minutes. The Google-managed certificate then takes about 15–60 minutes to become active; until then the HTTPS URL does not answer, and `make k8s-smoke` tests through a port-forward instead. `make k8s-setup` prints every IAM change before it makes it and is safe to re-run.

### Day to day

| Command | What it does |
|---|---|
| `make k8s-preview` | `pulumi preview --diff`: what `k8s-up` would change |
| `make k8s-up` | `pulumi up` at `IMAGE_TAG` (default: the current commit; fails fast if those images were not built) |
| `make k8s-status` | nodes, pods, Deployments, Services, the URL and the certificate status |
| `make k8s-smoke` | curl the public URL: the page, API health, adaptive next-cue, review, media flags |
| `make k8s-scale-demo [REPLICAS=6]` | the scaling demo below, logged to `docs/examples/k8s_scaling.log` |
| `make k8s-down` | `pulumi destroy`: delete the cluster and everything the program created (asks first) |

### Scaling demo

`make k8s-scale-demo` runs these commands and records their output:

```bash
gcloud container clusters get-credentials reminisce --zone us-east1-b
kubectl get nodes
kubectl -n reminisce scale deployment api-service --replicas=6     # more than one node holds
kubectl -n reminisce get pods -l app=api-service -o wide           # some Pending: no room yet
kubectl -n reminisce rollout status deployment api-service --timeout=15m   # the autoscaler adds nodes
kubectl get nodes
kubectl -n reminisce scale deployment api-service --replicas=1     # scale back down
kubectl get nodes                                                  # about 10 minutes later: idle nodes removed
```

The recorded run ([`docs/examples/k8s_scaling.log`](docs/examples/k8s_scaling.log), 2026-12-10): 1 node with 1 replica → scaled to 6, 4 pods Pending → the cluster autoscaler added 2 nodes and all 6 replicas ran on 3 nodes → scaled back to 1 → the autoscaler removed the two idle nodes.

---

## CI/CD and automated retraining

| Workflow | Runs on | What it does |
|---|---|---|
| [`ci.yml`](.github/workflows/ci.yml) | every push and pull request | ruff; 9 Python suites against Postgres + pgvector with an 80% line-coverage gate each; the Pulumi program's tests (80% gate); frontend ESLint, Vitest (80% gate) and build; every Docker image; the compiled pipeline matches the code; a generated dataset ingested end to end; Playwright and HTTP system tests on the compose stack; a test and coverage table on the run page |
| [`cd.yml`](.github/workflows/cd.yml) | CI succeeded on a push to `main`, or by hand | build and push the images at that commit, `k8s.sh up` (`pulumi up`), smoke test through the public URL, cluster status on the run page |
| [`retrain.yml`](.github/workflows/retrain.yml) | a push to `main` touching the trainer, simulator, features, scoring, pipeline or `data/**/*.dvc`, or by hand | run the Vertex AI pipeline on the latest recorded inputs and wait; if the gate promoted a new model, start `cd.yml` |

CD and retraining sign in with Workload Identity Federation as `reminisce-deploy` (no key file and no repository secret). **Status:** both are configured but have not run on GitHub yet (see [Known issues](#known-issues-and-limitations)). The same scripts run from a laptop: `make deploy STEP=build`, `make k8s-up`, `make k8s-smoke`, `make pipeline-run`.

### CD to GKE

- `cd.yml` deploys the commit CI tested. `pulumi up` changes only what differs from the last deploy: normally the image tag of the four Deployments (a rolling update with no downtime), plus a new migration Job when `db/` changed.
- One deploy at a time; a newer one waits rather than cancelling a rollout halfway.
- GitHub runs `workflow_run` workflows from the default branch, so `main` must be the default branch.
- One-time setup: `make cicd-setup ARGS=--set-gh-vars` (pool, provider, service account, repository variables) and `make k8s-setup` (the deploy account's GKE roles).
- The Cloud Run deployment is not touched by CD; `make deploy` updates it by hand ([Serverless deployment](#serverless-deployment)).

### Retraining and the gate

1. New data: `make synth-push` or `make data-push` uploads the simulator inputs of that data version and records them in `gs://<bucket>/datasets/sim-inputs/latest.json`; committing the `.dvc` pointers to `main` starts `retrain.yml`. A change to the model code starts it too.
2. `retrain.yml` runs `simulate → featurize → train → evaluate → register` on Vertex AI on those inputs (CI never reads the datasets, which also hold the real pilot data).
3. The register step promotes the model to `production` only if it passes every check below; otherwise it registers a `candidate` and says why.
4. If `production.json` changed, `retrain.yml` starts `cd.yml`, and `pulumi up` points recall-service at the new model. A rejected model never reaches users.

| Check (validation set) | Threshold | Why |
|---|---|---|
| AUC vs the per-memory baseline | must be higher | a model must beat "how often this memory was recalled before" |
| Expected calibration error (ECE) | ≤ 0.05 | the session policy uses p itself, not only its ranking |
| Log-loss vs the current production model, re-scored on the same rows | must be lower | a new model must beat what is served, on the same data |

Code: [`src/model-training/trainer/pipeline_steps.py`](src/model-training/trainer/pipeline_steps.py); the rule and why: [`docs/model_selection.md`](docs/model_selection.md). The last two promotions (M3 logistic, M4 MLP) are in [ML workflows](#ml-workflows).

---

## Milestone 4 how-tos

### Follow-up sessions (real recall data)

Laptop only; recordings and transcripts stay outside the repository
(`FOLLOWUP_WORK_DIR`, default `~/reminisce-followup-review`).

```bash
cd src/data-collector
uv run --frozen --group transcribe python followup.py transcribe \
    --calls-dir "<folder of call recordings>" --parsed <pilot review parsed.json>   # local faster-whisper
uv run --frozen python followup.py draft --real-dir ../../data/raw/real [--llm]     # draft scores + review sheet
# planned: a person checks every row of $FOLLOWUP_WORK_DIR/review.csv and sets confirmed=yes
# wave 2 instead: a blind second-model pass + rubric adjudication (scored_by: llm-crosschecked)
uv run --frozen python followup.py load --allow-unconfirmed [--to-db]   # rows -> data/raw/real/followup (DVC)
cd ../.. && uv run --project src/model-training --frozen python scripts/followup_eval.py \
    --attempts ~/reminisce-followup-review/out/attempts.parquet \
    --real-dir data/raw/real --out docs/examples/followup_eval.json                  # aggregates only
```

`followup_eval.py` scores with `models/release/recall` by default, which now holds the MLP. The committed `followup_eval.json` was scored with the M3 logistic model; pass `--model-dir` pointing at that model's folder to reproduce it exactly.

The `--llm` pass runs only for families that allowed external models, prints a cost estimate
first and stops above `FOLLOWUP_LLM_BUDGET_USD` (default $3). Method, deviations and results:
[`docs/collection/followup_results.md`](docs/collection/followup_results.md).

### The v3 generator (three writer providers)

```bash
make synth CONFIG=configs/synthetic/v3.yaml             # mock: templates + placeholders, free, any machine
make synth-estimate CONFIG=configs/synthetic/v3.yaml    # cost estimate, no API call (about $2.73 for v3)
MOCK_MODELS=false make synth CONFIG=configs/synthetic/v3.yaml   # real writers (cost guard, YES=1 above the limit)
make synth-validate CONFIG=configs/synthetic/v3.yaml && make synth-push
```

Providers and models come from `.env`: `GENERATOR_MODEL_OPENAI` (`gpt-6-luna`),
`GENERATOR_MODEL_ANTHROPIC` (`claude-haiku-5-5`, needs `ANTHROPIC_API_KEY`),
`GENERATOR_MODEL_GEMINI` (`gemini-3.8-flash` on Vertex AI with your gcloud
application-default credentials, `GEMINI_LOCATION=global`). A provider without credentials
hands its families to the OpenAI writer. Then `make simulate GENERATED=v2,v3` and
`make experiments` retrain on the larger dataset. Details:
[`docs/synthetic_data.md`](docs/synthetic_data.md#v3-three-writer-providers-and-a-persona-engine-milestone-4).

### E3 tuning sweeps on Vertex AI

```bash
DRY_RUN=1 SIM_DIR=data/simulated/current RESULTS_DIR=src/model-training/experiments/results/v3 make e3-vertex   # print the job specs
SIM_DIR=data/simulated/current RESULTS_DIR=src/model-training/experiments/results/v3 make e3-vertex             # one CPU job per model family
```

It uploads the simulated dataset to `gs://$GCS_BUCKET/datasets/sim/<version>/`, pushes the
training image, and starts one custom job per tunable model family (HLR, logistic, LightGBM,
MLP), billed to the Google Cloud project. It does not wait; when the jobs finish it prints the
command that copies the results next to E1 and runs selection locally.

---

## Architecture

![Reminisce system architecture](docs/figures/architecture.svg)

**How the pieces work together.** Users reach the GKE cluster only through the HTTPS Ingress; nginx serves the React app and proxies `/api` to api-service. Uploads go to data-processor, which turns photos and voice notes into facts and retrieval chunks in Cloud SQL (pgvector), keeping every model output an unverified guess until a family member confirms it in the Review queue; Ask answers only from this family's retrieved memories, with citations. Offline, DVC-versioned synthetic datasets feed the Vertex AI pipeline, whose gate alone can promote the model recall-service serves, and GitHub Actions tests every push and is configured to deploy with Pulumi (not yet run on GitHub). PNG for slides: [`docs/figures/architecture.png`](docs/figures/architecture.png).

The full design (user flows, data flow, sequence diagrams, API contract) is in [`docs/design.md`](docs/design.md). The same containers run locally under Docker Compose, on GKE (Milestone 5) and on Cloud Run (the fallback). Boxes name the local service; the GKE and Cloud Run names are in the table below.

```mermaid
flowchart LR
    subgraph data["Data (versioned)"]
        SYN["data/synthetic/families<br/>seed set, git"]
        GEN["data/synthetic/generated<br/>DVC → GCS"]
        REAL["data/raw/real<br/>DVC → GCS, never deployed"]
        CACHE["data/cache<br/>recorded model outputs"]
        GT["data/ground_truth<br/>hidden, DVC"]
    end
    subgraph offline["Data creation (Raadhay)"]
        SG["synthetic-generator<br/>plan · write · media · truth · validate"]
        IN["intake CLI<br/>consent · EXIF strip · publish"]
    end
    SG --> GEN
    IN --> REAL
    subgraph pipeline["Ingestion (Raadhay) · collector: Cloud Run job · processor: GKE"]
        COL["data-collector<br/>one-shot job<br/>validate · consent · register"]
        PROC["data-processor :8100"]
    end
    subgraph models["Models (behind models.py)"]
        W["OpenAI whisper-1<br/>transcript + word timestamps"]
        V["OpenAI gpt-6.1-terra<br/>scene description"]
        X["OpenAI gpt-6.1-terra<br/>event extraction"]
        E["BAAI/bge-small-en-v1.5<br/>fastembed, local, 384-d"]
    end
    PG[("PostgreSQL 17 + pgvector<br/>local container · Cloud SQL in the cloud")]
    subgraph app["App (Zani) · GKE Deployments in the cloud"]
        API["api-service :8000<br/>FastAPI · retrieval · uploads · review<br/>sessions · progress · schedule · Ask"]
        FE["frontend :3000<br/>React + nginx"]
        RS["recall-service :8200<br/>/predict · /model"]
    end
    CHAT["Chat model gpt-6.1-terra<br/>or recorded answer or template"]
    subgraph ml["Recall model training (Milestone 3)"]
        SIM["session-simulator<br/>simulated sessions"]
        TR["model-training<br/>trainer · experiments · evaluate"]
        VX["Vertex AI<br/>custom job + pipeline"]
        WB["W&B<br/>runs + Model Registry"]
        BK[("GCS bucket<br/>models/recall/ · runtime/")]
    end
    LOG["Cloud Logging + Monitoring<br/>JSON logs · metrics · alert"]

    SYN --> COL
    REAL -->|local only| COL
    GEN --> COL
    COL -->|pending uploads + data version| PG
    PG --> PROC
    PROC --> W & V & X & E
    CACHE <-->|mock replay / record| PROC
    PROC -->|events · facts · people · chunks| PG
    FE -->|/api| API
    API -->|family-scoped SQL + vector search| PG
    API -->|query embedding| E
    API -->|new upload| PROC
    API -->|features → p| RS
    API -->|Ask| CHAT
    GT --> SIM --> TR
    VX -->|runs| TR
    TR --> WB
    TR -->|register step| BK
    BK -->|production model| RS
    API & RS & PROC -.->|stdout| LOG
```

In the cloud the services listen on 8080, Postgres is Cloud SQL (through the Auth Proxy on GKE), the synthetic data and recorded model outputs are mounted read-only from GCS, and secrets come from Secret Manager. See [Deploying to Kubernetes](#deploying-to-kubernetes-gke) and [`docs/deployment.md`](docs/deployment.md). A step-by-step walk through one upload, the provenance rules and retrieval is in [`docs/architecture.md`](docs/architecture.md).

### Services

| Local name | On GKE (Milestone 5) | Cloud Run name (fallback) | Port (local) | What it does |
|---|---|---|---|---|
| `postgres` | Cloud SQL through an Auth Proxy sidecar; migrations by Job `db-migrate-<hash>` | — (Cloud SQL `reminisce-pg`; schema applied by job `db-init`) | 5433 (127.0.0.1 only) | PostgreSQL 17 + pgvector; schema from `db/init.sql` |
| `data-collector` | — (the Cloud Run job loads the shared database) | `data-collector` (job) | — | one-shot job: load and validate data, enforce consent, register uploads as `pending`, record the data version |
| `data-processor` | Deployment, cluster-internal | `data-processor` (service, private) and `data-processor-batch` (job) | 8100 (127.0.0.1 only) | process all pending uploads on startup, then `POST /process/{id}` for new ones |
| `api-service` | Deployment, reached through the frontend's `/api` | `api-service` (service) | 8000 (127.0.0.1 only) | REST API for the app; OpenAPI docs at http://localhost:8000/docs |
| `frontend` | Deployment behind the Ingress (HTTPS) | `frontend` (service) | 3000 (127.0.0.1 only) | React app served by nginx; `/api/*` is proxied to api-service |
| `recall-service` | Deployment, cluster-internal | `recall-service` (service) | 8200 (127.0.0.1 only) | serves the recall model: `/health`, `/model`, `/predict` |
| `synthetic-generator` | — | — | — | CLI (compose profile `generate`, not in `make run`): generate, validate and label synthetic datasets; usually run on the host with `make synth` |
| `session-simulator` | — | — (runs inside the model-training image on Vertex AI) | — | CLI: simulated sessions from hidden ground truth (`make simulate`, `make simulate-to-db`) |
| `model-training` | — | — (Vertex AI custom job and every pipeline step) | — | CLI + image: trainer, experiments, evaluation |
| `ml-workflow` | — | — (Vertex AI Pipelines) | — | CLI: compiles and submits the Vertex AI pipeline |

Every container listens on 8080 in the cloud (GKE and Cloud Run). Compose health checks enforce the local startup order: postgres healthy → db-migrate applies `db/migrations` → collector exits 0 → processor healthy (after its batch) → api healthy → frontend. recall-service starts before api-service, which does not wait for it to be healthy (the API falls back to the baseline without it).

### Ownership

| Area | Owner | Covers |
|---|---|---|
| Data and ingestion | Raadhay | synthetic and real data, data-collector, data-processor, models, provenance rules, entity resolution, conflict detection, DVC, GCP |
| App and serving | Zani | api-service, retrieval, frontend, Docker Compose, tests, CI |

### Models

All model IDs come from environment variables and are recorded on every pipeline run (`pipeline_runs.models`, shown in the app footer).

| Step | Model (pinned) | Settings | Why |
|---|---|---|---|
| Transcription | OpenAI `whisper-1` | `verbose_json`, word + segment timestamps, filler-word prompt | Word timestamps give us pauses and speech rate; the prompt keeps "um" and "uh" |
| Photo description | OpenAI `gpt-6.1-terra` | no reasoning (`effort="none"`), `detail="high"`, Structured Outputs | Cheap vision model; the strict schema allows scene fields only |
| Event extraction | OpenAI `gpt-6.1-terra` | low reasoning, Structured Outputs | Reliable JSON with a claimed source per field |
| Embeddings | `BAAI/bge-small-en-v1.5` via fastembed | 384-d, cosine, local ONNX | Strong small retrieval model; runs on CPU with no torch, network or cost |
| Synthetic family text, v2 | OpenAI `gpt-5-mini-2025-08-07` (`GENERATOR_MODEL`) | low reasoning, Structured Outputs, prose only | Code fixes every fact; runs once per dataset, cached by content hash and versioned in DVC |
| Synthetic photos | OpenAI `gpt-image-2-2026-04-21` (seed set: `gpt-image-1`, now retired) | 1024², medium quality | Seed photos were generated once and committed; generated datasets go to DVC |
| Synthetic voices | OpenAI `gpt-4o-mini-tts-2025-12-15` | one distinct voice per speaker, scripts with fillers and pauses | Seed voices committed; generated ones go to DVC |
| Ask answers (M4) | OpenAI `gpt-6.1-terra` (`CHAT_MODEL`) | Structured Outputs `{answer, cited ids, grounded}`; top 5 memories above cosine 0.62 | Outlives the Dec 11 gpt-5-mini shutdown; recorded answers replay in mock mode and the cloud |
| Synthetic family text, v3 (M4) | OpenAI `gpt-6-luna`, Anthropic `claude-haiku-5-5`, Google `gemini-3.8-flash` (Vertex AI) | per-family provider, each SDK's structured output, personas as style only | Three voices instead of one; the plan fixes every fact |
| Follow-up transcription (M4) | faster-whisper `large-v3-turbo` (local, int8 CPU) | word timestamps | No pilot audio leaves the laptop |
| Recall model (M4) | MLP (scikit-learn), one hidden layer of 64, alpha 0.01; served as `mlp-sim-8567dcad-4da811-kn9ivuvw` (W&B `recall-mlp:v39`) | 17 features from `reminisce_common/features.py`, trained on v3 simulated sessions | Selected by the same pre-stated rule over six model families; test AUC 0.675, ECE 0.011. M3 served logistic regression (C = 0.001). See [The recall model](#the-recall-model) and [`docs/model_selection.md`](docs/model_selection.md) |

How a photo becomes a searchable memory (the RAG pipeline in eleven steps), the database schema and why ingestion is reproducible are in [`docs/architecture.md`](docs/architecture.md#the-rag-pipeline-in-eleven-steps).

---

## Data

| | Families | Memories | Photos | Voice notes | Stored in | DVC tag |
|---|---|---|---|---|---|---|
| Synthetic seed set | 3 | 24 | 25 | 12 | git (test fixtures) | (in git) |
| Synthetic generated, `v2` | 30 | 251 | 260 | 84 | DVC → private GCS bucket | `data-v2` |
| Real (team pilot) | 2 | 11 | 11 | 0 | DVC → private GCS bucket | `data-v2.1` |
| Real (pilot batch, `data-v3`) | 10 | 50 | 50 | 50 | DVC → private GCS bucket | `data-v3` |
| Real follow-up rows (wave 2) | 10 | 50 cues | — | — (calls stay on the team laptop) | DVC → private GCS bucket | `data-v4` (model-scored, cross-checked; not human-reviewed) |
| Synthetic generated, `v3` (M4) | 299 | 2,399 | placeholders | placeholders | DVC → private GCS bucket | `data-v5` |

- **Seed set** (`data/synthetic/families/`). Each seed family has a focal person (healthy baseline, mild decline, moderate decline) and 3–4 relatives. The seed data includes two hard cases on purpose: two relatives in `fam-okafor` upload the same citizenship ceremony as 1992 and 1993 (conflict detection), and in `fam-russo` the same person appears as "Grandpa Joe" and "Joseph Russo" (entity resolution).
- **Generated** (`data/synthetic/generated/`). Generated datasets add diversity and labeled hard cases at scale: same-event pairs (some with a conflicting year or place), aliases, near-miss pairs (different memories with the same people and place) and sparse items, plus single-uploader and friends-only families. The `v2` numbers above are from its real-model run (gpt-5-mini text, gpt-image-2 photos, gpt-4o-mini-tts voices; about $14.43); how generation and validation work is in [`docs/synthetic_data.md`](docs/synthetic_data.md).
- **Real, team pilot** (`data/raw/real/`). It follows [`docs/real_data_protocol.md`](docs/real_data_protocol.md): each of us told the story behind our own photos, and the other uploaded them as the "family member." Both of us consented. Photos were converted to JPEG with all metadata stripped.
- **Real, 10-person pilot batch** (`data/raw/real/`, `data-v3`). Each participant gave 5 photos, a written description of each and one recording talking through all five, cut into per-memory clips (67 min of speech in total). All 50 went through the intake CLI and were ingested with real models (100 of 100 media items, 0 failures); the responses are recorded in `data/cache/real` so the pilot replays in mock mode. Aggregates only (no content) in [`docs/examples/pilot_summary.md`](docs/examples/pilot_summary.md); how this batch differs from the standard protocol in [`docs/real_data_protocol.md`](docs/real_data_protocol.md#the-november-2026-pilot-batch-data-v3).
- **Generated v3** (Milestone 4, `data-v5`): 299 families (300 planned, 1 dropped), text only, written by OpenAI `gpt-6-luna` (104 families, including 5 handed over by Anthropic), Anthropic `claude-haiku-5-5` (95) and Google `gemini-3.8-flash` on Vertex AI (100), with a persona per uploader; all 12 checks pass; $1.37 in total. Placeholder photos and silent voice notes keep it ingestible for free. [`docs/synthetic_data.md`](docs/synthetic_data.md), [report](docs/examples/synthetic_report_v3.md).
- **Follow-up rows** (Milestone 4, `data-v4`): the pilot's second session, one `recall_attempts` row per photo shown, scored by two models with rubric adjudication and not reviewed by a person (`scored_by: llm-crosschecked`), in `data/raw/real/followup/`. Recordings and transcripts are never versioned. [`docs/collection/followup_results.md`](docs/collection/followup_results.md).
- **Hidden ground truth** (`data/ground_truth/`, and `data/ground_truth/generated/` for generated data) holds each simulated person's memory strength and forgetting rule, for evaluating the recall model. The simulator supports three rules (exponential, power law, retrograde gradient); two seed families and most generated ones forget by rules the recall model does not assume.
- **Simulated sessions** (`data/simulated/current/`, from `make simulate`): data version `sim-61252b2a-da44f9`, 33 families (3 seed + 30 generated), 5,940 sessions, 40,626 cues.

### Data version IDs

The data version ID is `syn-<hash of the seed set>+gen-<hash of generated data or none>+real-<DVC md5 or none>`. The collector computes it at the start of every run and writes it to `pipeline_runs`. The app footer shows it. Simulated session sets have their own ID (`sim-…`), which every W&B run records.

| Container | Reads | Data version |
|---|---|---|
| data-collector | `data/synthetic/` (seed, and generated if `SYNTHETIC_SETS` includes it) and `data/raw/real/` from the mounted volume | computes the ID and writes a `pipeline_runs` row |
| data-processor | uploads registered by the collector, their media files, and `data/cache/` | stamps the events, facts and chunks it writes with that run's `pipeline_run_id` |
| api-service | the database, plus media files to serve them | serves `/runs/latest` so the UI shows the version |

Any memory can be traced back to the data version and model versions that produced it. Reproducing a version (`git checkout data-v2.1`, then `make data-pull`) and the DVC commands are in [`docs/data_versioning.md`](docs/data_versioning.md).

### Privacy rules

- **Consent.** The collector rejects real uploads without consent, and the intake CLI asks for consent per item. App uploads must consent to storage (400 otherwise) and say separately whether outside AI services may be used; an external model is called only if the family and the upload both allow it. Per-family consent for model APIs (`allow_external_models`) defaults to false. In the team pilot only Zani's photos were sent to OpenAI; all 10 pilot-batch participants opted in.
- **Metadata stripping.** The intake CLI converts HEIC to JPEG and strips EXIF/GPS. Photos uploaded through the app are re-encoded from pixels only, so EXIF data such as GPS is never stored.
- **Family scoping.** Every query is scoped by `family_id`. DB helpers reject family-scoped SQL without a `family_id` parameter, API routes 404 on another family's resources, and tests check that retrieval never crosses families.
- **Real data never in git or in the cloud deployment.** It lives only in the private GCS bucket through DVC. The cloud (GKE and Cloud Run) mounts only the synthetic runtime data from the bucket (`REAL_IN_CLOUD=false` on Cloud Run).
- **Ground truth is read only by the session simulator.** No ingestion or app container mounts it and no service reads it; only the session simulator does (also when the trainer's `simulate` and `policy` steps call it), so the system cannot learn its own simulator's assumptions.

---

## The recall model

The recall model predicts the probability that a person recalls a memory **unaided** if we
cue it now, from 17 features built by one function shared by training and serving
(`reminisce_common/features.py`). It was selected by a rule written before the experiments ran
([`docs/model_selection.md`](docs/model_selection.md)).

| | v2 (Milestone 3) | v3 (Milestone 4) |
|---|---|---|
| Simulated people / cues | 33 / 40,626 | 332 / 403,264 (`sim-8567dcad-4da811`) |
| Selected (after E3 tuning) | logistic regression, C = 0.001 | **MLP**, one hidden layer of 64, alpha 0.01 |
| Test AUC / log-loss / ECE | 0.633 / 0.667 / 0.041 | 0.675 / 0.624 / 0.011 |
| Ceiling (simulator's own p) | 0.725 | 0.730 |
| Selection-only adaptive − baseline composite | +0.012 [+0.008, +0.015] (140 units) | +0.002 [+0.001, +0.003] (1,340 units) |

- **The selected model changed.** With ten times the data the rule picks an MLP over logistic
  regression: MLP and LightGBM are within the 0.005 tie band (LightGBM's validation log-loss
  0.6322, MLP 0.6330), so the simpler MLP wins; tuned logistic (0.6386) is outside the band.
  This answers the M3 point that sparse data limited model sophistication.
- **The adaptive gain shrank** to +0.002, positive but tiny; the pre-registered hint-start
  policy loses again (−0.271 [−0.275, −0.267]).
- **Writer and persona text never reaches the recall model** (its features come from the
  plan, not the prose), so v3's gains come from ten times more simulated people and timelines.
- **Served model: the MLP.** Pipeline run `reminisce-recall-20261201235735` retrained it on v3
  (`sim-8567dcad-4da811`, the experiments' data) and got the same validation numbers as the
  selection (AUC 0.664, log-loss 0.633, ECE 0.011), so the result reproduced. The gate re-scored
  the M3 logistic model on the same validation rows (AUC 0.654, log-loss 0.640); the MLP beat
  it and was promoted (`recall-mlp:v39`). recall-service (Cloud Run and GKE) serves
  `mlp-sim-8567dcad-4da811-kn9ivuvw`. Caveat: the split is by hashed order, so adding v3's
  families moved 4 of the logistic's v2 training families into the new validation set, which
  flatters the logistic in this comparison; the MLP still won. A fixed-threshold hash split
  was planned for M5 and is not done yet ([Known issues](#known-issues-and-limitations)).

E3 ran as four parallel Vertex AI custom jobs (`reminisce-e3-<family>-20261202-014233`); every
run, with its W&B link, is in [`docs/examples/experiments_v3.md`](docs/examples/experiments_v3.md).
Experiments are tracked in the W&B project
[`raadhaypatel-work/reminisce-recall`](https://forge.coreweave.com/wandb/raadhaypatel-work/reminisce-recall).
Full Milestone 3 detail (E1–E5, selection, test set): [Recall model details](#recall-model-details-milestone-3);
v3: [`docs/examples/experiments_v3.md`](docs/examples/experiments_v3.md);
side by side: [`docs/examples/experiments_v2_v3.md`](docs/examples/experiments_v2_v3.md).

## Evaluation

- **Per session**: a report card (recall credit, unaided rate, hint cost, resonance, latency,
  coverage, composite), the same code for simulated sessions and real ones in the Progress
  view (`reminisce_common/scoring.py`).
- **Overall**: model quality on held-out families, and adaptive vs fixed-hint vs random on
  the same simulated people with bootstrap CIs.
- **Per memory (new)**: calibration per memory, recall by life period and emotional weight,
  and per-memory trajectories, with targets set before the v3 results. On v3 the
  per-memory calibration target is met (median gap 0.063); the group target is just missed for
  recent memories (−0.050), and the trajectory target is not met (correlation 0.172 vs 0.5).
- **Real data**: the pilot follow-up, as a sanity check on the simulator and the model
  (aggregates only; rows scored by two models with a rubric cross-check, not human-reviewed).
  All 50 cues were recalled unaided (1.0; 47 / 47 where the notes were not seen), median
  latency 4.6 s after 18.4–20.5 days. The M3 logistic model (production at the time; the MLP
  has not been scored on the follow-up) predicted a mean p of 0.512
  (Brier 0.238, log-loss 0.670; no AUC with one outcome class) and the simulator's healthy
  baseline 0.44: both under-predict this group of healthy young adults, who are at the
  ceiling. About two thirds of each memory's verified facts came back (mean share 0.67), and
  every memory gained new details. n = 50 is a sanity check, not an evaluation
  ([results](docs/collection/followup_results.md#results)).

Details: [`docs/design.md` §11](docs/design.md#11-evaluation),
[`docs/evaluation_plan.md`](docs/evaluation_plan.md), and the Milestone 3 results in
[Evaluation details](#evaluation-details-milestone-3).

---

## MLOps how-tos

### Advanced training workflows

1. **W&B setup** (optional; without a key everything runs with `WANDB_MODE=offline`): in `.env` set `WANDB_API_KEY`, `WANDB_ENTITY` and `WANDB_BASE_URL` (our W&B runs on CoreWeave: `https://api.forge.coreweave.com`).
2. **Simulate sessions** from the ground truth: `make simulate` (writes `data/simulated/current/`, data version `sim-…`). `make feature-parity` checks that training and serving build the same features.
3. **Train one model**: `make train` (the selected config, `src/model-training/configs/recall.yaml`) or `make train MODEL=hlr`. The run appears in W&B with the model as an artifact.
4. **All experiments**: `make experiments` (E1–E5, selection, the single test evaluation, the policy comparison), then `make experiments-report`.
5. **On Vertex AI**: `make train-iam` once (Artifact Registry repo, the `reminisce-train` service account, the `wandb-api-key` secret), then `make train-vertex`. It builds and pushes the training image, uploads the simulated dataset, and creates a CPU custom job (e2-standard-4) from [`src/model-training/vertex/job.yaml`](src/model-training/vertex/job.yaml). The W&B key comes from Secret Manager. Follow it in the Console (Vertex AI → Training → Custom jobs) or with `gcloud ai custom-jobs list --region us-east1`. Our run: `customJobs/5238705820069265408`, W&B run `9woze0uo`.

**Multi-GPU: not applicable.** A linear model on ~23k training rows × 17 features trains in seconds on one CPU, and no model family uses a GPU.

### Serverless deployment

The Milestone 3–4 deployment on Cloud Run, now the fallback (the primary is [GKE](#deploying-to-kubernetes-gke)). It also sets up what GKE shares: the service accounts, secrets, Cloud SQL, and the runtime data in the bucket. Cloud settings come from `.env` (`GCP_PROJECT`, `GCP_REGION`, `GCS_BUCKET`) and [`src/deployment/config.env.example`](src/deployment/config.env.example) (copy to `config.env` to override). The scripts are in [`src/deployment/scripts/`](src/deployment/scripts/), one per make target ([`src/deployment/README.md`](src/deployment/README.md)).

```bash
make gcp-bootstrap && make gcp-db   # once: APIs, service accounts, secrets, Cloud SQL + schema
make deploy                         # build, push, upload data, jobs, ingest, services
make deploy STEP=services           # redeploy only the services (e.g. after a new production model)
make gcp-monitoring                 # metrics, dashboard, alert
make smoke-cloud                    # curl every deployed service
make cloud-pause / make cloud-resume
make cloud-teardown                 # delete everything except the bucket, GKE included (asks first)
```

- `STEP` is one of `build`, `data`, `migrate`, `services`, `jobs`, `ingest`. Images are tagged with the git commit; `IMAGE_TAG=<commit> make deploy` redeploys images built earlier.
- `make deploy` reads each service's current min-instances and keeps it, so a redeploy does not undo `demo-warm`.
- `make demo-warm` keeps one instance of frontend, api-service and recall-service running (no cold starts; about $1.40/day idle). `make demo-cold` scales them back to zero.
- `make cloud-pause` stops Cloud SQL (about $0.30/day while running), the only Cloud Run-side resource that costs money while idle. The GKE nodes cost money while the cluster exists; `make k8s-down` deletes it.

Details, the service accounts and the cost table: [`docs/deployment.md`](docs/deployment.md).

### ML workflows

```bash
make pipeline-local     # simulate → featurize → train → evaluate → register, locally, W&B offline
make pipeline-compile   # rewrite src/ml-workflow/pipeline.yaml (CI checks it compiles)
make pipeline-run       # submit to Vertex AI Pipelines (root gs://$GCS_BUCKET/pipeline-root)
```

Every step is a container step running one `trainer` subcommand in the model-training image, so `make pipeline-local` runs the exact same commands with no credentials. Follow a cloud run in the Console (Vertex AI → Pipelines) or with `uv run --project src/ml-workflow --frozen python src/ml-workflow/run.py status <name>`.

**The register gate.** The register step promotes to `production` only if the model beats the per-memory baseline on validation AUC, its ECE is within 0.05, and its validation log-loss beats the current production model's; otherwise it registers `candidate` and says why. The evaluate step re-scores the production model on the run's own validation rows (`evaluate --models-root`; the report's `production_val`), so the comparison is on the same data. Run `reminisce-recall-20261111232249` (M3) passed (val AUC 0.664 vs per-memory 0.621, ECE 0.023) and was promoted. Run `reminisce-recall-20261201235735` (M4, v3) passed with the MLP (val AUC 0.664 vs per-memory 0.619, ECE 0.011, log-loss 0.633 vs production's 0.640 on the same rows) and was promoted.

### Production monitoring

- **Scope:** the dashboard and the alert below were built for Cloud Run and do not yet cover GKE; the GKE pods write the same JSON logs to stdout, which GKE sends to Cloud Logging by default (the nodes have the log-writer role), but the request metrics and the alert are Cloud Run's (see [Known issues](#known-issues-and-limitations)).
- **What is monitored:** Cloud Run request counts by status class, latency p95 and instances; four log-based metrics (`reminisce_errors`, `recall_prediction_latency`, `recall_predicted_p`, `adaptive_fallback`); one alert on api-service 5xx (more than 5 in 5 minutes).
- **Logs:** Cloud Console → Logging → Logs Explorer; ready-made queries in [`docs/monitoring.md`](docs/monitoring.md). Locally: `make logs` and `logs/<service>.jsonl`.
- **Dashboard:** Cloud Console → Monitoring → Dashboards → "Reminisce (M3)" (8 charts, including Ask questions and "no memory found").
- **Alert e-mails** go to the team's gcloud account; `make gcp-monitoring` creates the channel.
- **Experiments:** the W&B project above.

Set up with `make gcp-monitoring` (safe to re-run). Request logs carry the path only; no memory text, name or query string is logged.

### Model registry

- **W&B artifacts `recall-logistic` and `recall-mlp`** (one per model family) with aliases `candidate` and `production`. Only the pipeline's register step sets them, through the gate above.
- **Production now = `recall-mlp:v39`** (`raadhaypatel-work/reminisce-recall/recall-mlp:v39`), model `mlp-sim-8567dcad-4da811-kn9ivuvw`, from pipeline run `reminisce-recall-20261201235735` (M4). `gs://reminisce-dvc-rmz/models/recall/production.json` points at it; `make k8s-up` (GKE) and `make deploy` (Cloud Run) pin recall-service to its folder through that pointer.
- **M3 production was `recall-logistic:v18`**, from pipeline run `reminisce-recall-20261111232249` / W&B run `45xet5bd`, files at `gs://reminisce-dvc-rmz/models/recall/logistic-sim-61252b2a-da44f9-45xet5bd/`.
- `GET /model` on recall-service reports the registry alias and version (for example `production`, `v39`), the W&B run and the data version.
- **Vertex AI Model Registry:** the M3 logistic model is uploaded as `reminisce-recall`, model ID `6039206154024779776`, version 1. It is a registry entry only: recall-service serves the model, and no Vertex endpoint is deployed. The upload command is in [`src/ml-workflow/README.md`](src/ml-workflow/README.md).
- Locally, recall-service serves a small committed copy of the selected model from `models/release/recall/`, so a fresh clone needs no W&B or GCP.

---

## API

```bash
API=http://localhost:8000      # or <GKE URL>/api, or https://api-service-xrfclq4icq-ue.a.run.app (Cloud Run)
RECALL=http://localhost:8200   # or https://recall-service-xrfclq4icq-ue.a.run.app (cluster-internal on GKE)

curl -s $RECALL/model                                      # version, W&B run, alias, metrics
curl -s -X POST $RECALL/predict -H 'Content-Type: application/json' \
  -d '{"features": {"bias": 1, "sqrt_unaided": 1, "sqrt_hinted": 1, "sqrt_missed": 0,
       "memory_age_decades": 5.5, "lp_childhood": 0, "lp_young_adult": 0, "lp_midlife": 1,
       "lp_recent": 0, "emotional_weight": 1, "sqrt_verified_facts": 2, "has_conflict": 0,
       "n_people": 2, "has_voice_note": 1, "connectivity": 3, "last_hint_level": 1,
       "log_delta_days": 2.079, "delta_days": 7}}'
curl -s $API/families/fam-russo/recall-predictions          # p for every memory
curl -s -X POST $API/families/fam-russo/sessions -H 'Content-Type: application/json' \
  -d '{"kind": "adaptive"}'                                 # -> session id
curl -s "$API/families/fam-russo/adaptive/next-cue?session_id=<id>"   # memory, start hint, p, ladder
curl -s -X POST $API/families/fam-russo/chat -H 'Content-Type: application/json' \
  -d '{"message": "Where did Mom and Dad meet?"}'           # Ask: answer, citations, source
curl -s $API/families/fam-okafor/progress                   # report card per practice session
curl -s $API/families/fam-okafor/schedule/suggested         # next date and the memories due
```

Key endpoints:

- Both services: `GET /` returns the service name and where to start. recall-service answers `{"service": "recall-service", "docs": "/docs", "health": "/health", "model": "/model"}`; api-service answers the same with `"families": "/families"` in place of `/model`.
- recall-service: `GET /health`, `GET /model`, `POST /predict`.
- api-service, Milestone 5: `/auth/signup`, `/auth/login`, `/auth/logout`, `/auth/me`, `POST /families`, `POST /families/{id}/members` ([Accounts and private families](#accounts-and-private-families)). Every family route now also checks that the caller may see the family.
- api-service, Milestone 4: `GET /families/{id}/review` with fact decisions (`POST …/facts/{fid}/review`, `…/review/undo`), person confirmation and merge (`…/people/{pid}/merge`) and photo/voice flags; `GET /families/{id}/progress` and `…/memories/{eid}/history`; `GET/POST/PATCH /families/{id}/schedule` and `…/schedule/suggested`; `POST /families/{id}/chat` (Ask); consent fields on uploads; `start_hint_level` on attempts.
- api-service, Milestone 3: `GET /families/{id}/adaptive/next-cue`, `GET /families/{id}/recall-predictions`, and `kind: "adaptive"` sessions. If recall-service is down, slow or failing, the next-cue falls back to the baseline (`policy: baseline_fallback`).
- api-service, Milestone 2: families, memories, retrieval, uploads, baseline sessions, and `GET`/`POST /families/{id}/duplicate-candidates`.

Every route in one table: [`docs/design.md` §7](docs/design.md#7-api-contract-summary). The Milestone 3 and 4 endpoints, with request and response examples: [`docs/api.md`](docs/api.md). Every endpoint is in the OpenAPI docs at `/docs` on each service.

### API tests

- Milestone 5: `src/api-service/tests/test_auth.py` (password hashing, only the token hash stored, login, logout and expiry, private families, adding members, every family route checks access, the `__Host-` cookie, cross-site writes refused, throttling); `src/deployment/pulumi/tests/test_stack.py` (the Pulumi program against Pulumi's mocks).
- Milestone 4, in `src/api-service/tests/`: `test_review.py` (the review queue, confirm as a verified copy, reviewer rules, chunk rebuild, undo, person merge), `test_media_flags.py` (a "wrong photo" answer detaches the voice note), `test_progress.py` (report cards, history, schedule, the suggestion rule), `test_chat.py` (score floor, citations limited to retrieved ids, consent, cached replay, public demo, a note carrying an instruction); every new route has a cross-family 404 test.
- `src/api-service/tests/`: `test_adaptive.py` (adaptive sessions with recall-service mocked, the baseline fallback, public demo mode), `test_api.py` (integration tests against Postgres, including the baseline session flow and `GET /`), `test_duplicates.py` (duplicate candidates, never across families), `test_hints.py` (the baseline hint ladder uses only verified, undisputed facts).
- `src/model-deploy/tests/test_service.py`: recall-service `/`, `/health`, `/model` and `/predict` with a locally saved model.
- Run them with `make test` (models mocked, Postgres in Docker). They run in CI on every push and pull request: [`.github/workflows/ci.yml`](.github/workflows/ci.yml) has a matrix over all 9 Python services and a job for the Pulumi program.
- `make k8s-smoke` checks the GKE deployment through its public URL; `make smoke-cloud` checks Cloud Run: `/health`, `/model`, `/predict` and the adaptive next-cue.

---

## Testing

| Suite | Tests | Line coverage | Gate in CI |
|---|---:|---:|---|
| api-service | 125 | 98% | ≥ 80% |
| common | 91 | 89% | ≥ 80% |
| data-collector | 58 | 91% | ≥ 80% |
| data-processor | 53 | 93% | ≥ 80% |
| synthetic-generator | 57 | 95% | ≥ 80% |
| session-simulator | 24 | 98% | ≥ 80% |
| model-training | 72 | 92% | ≥ 80% |
| model-deploy (recall-service) | 16 | 99% | ≥ 80% |
| ml-workflow | 13 | 99% | ≥ 80% |
| **9 Python services** | **509** | 89–99% | ≥ 80% each |
| Pulumi program (`src/deployment/pulumi`, Pulumi mocks) | 14 | 90% | ≥ 80% |
| frontend (Vitest + Testing Library) | 138 | 97.3% | ≥ 80% |
| browser end to end (Playwright, desktop + phone, axe) | 12 flows × 2 = 24 | | must pass |
| HTTP system (`tests/system/`) | 6 | | must pass |

- Measured locally on the current commit in mock mode against Postgres 17 + pgvector; CI recomputes them on every push and pull request and fails any suite below 80% of lines.
- The spec asks for 70% on the API and backend; our TF's standard is 80% on every component, so that is the gate. Since Milestone 4, model-training went from 69% to 92% and session-simulator from 78% to 98%.
- What is not covered, module by module, and the strategy, tools and how to run each suite: [`docs/testing.md`](docs/testing.md).

```bash
make test             # pytest for the 9 Python services and the Pulumi program (Postgres in Docker, models mocked)
make test-frontend    # Vitest with a coverage table (Node 22)
make run              # then, against the running app:
make test-e2e         # Playwright: desktop Chrome + Pixel 7, axe on every view
make test-system      # HTTP system tests in tests/system/ against http://localhost:8000
make lint             # ruff + ESLint + the docs link check
```

`npx playwright show-report e2e-results/report` (from `src/frontend/`) opens the HTML report.

### Pre-commit hooks

`make hooks` installs them once ([`.pre-commit-config.yaml`](.pre-commit-config.yaml)); they run on `git commit`, on the staged files only:

| Hook | Runs when |
|---|---|
| ruff check and ruff format (check) | any Python file |
| ESLint | a frontend `.js`/`.jsx` file |
| Vitest, the tests related to the changed files | a frontend source file |
| the unit tests of every Python service the commit touches ([`scripts/precommit_tests.sh`](scripts/precommit_tests.sh); fast: no coverage, stop at the first failure) | a `.py`, `.toml` or `.lock` file under `src/` |
| detect-private-key, large files (> 2 MB), YAML and TOML syntax, merge-conflict markers | every commit |

CI runs the same tools on every push and pull request, so a commit made without the hooks is still checked.

---

## Evidence

**Milestone 5:**

| Evidence | Link |
|---|---|
| App: sign in, the account sheet with a private family, that family on a phone | [`m5_signin_desktop.png`](docs/screenshots/m5_signin_desktop.png), [`m5_account_desktop.png`](docs/screenshots/m5_account_desktop.png), [`m5_private_family_phone.png`](docs/screenshots/m5_private_family_phone.png) (all M5 shots: [`docs/screenshots/README.md`](docs/screenshots/README.md#milestone-5)) |
| App: model guesses kept apart from confirmed facts, and a guess confirmed in Review | [`m5_memories_unverified_desktop.png`](docs/screenshots/m5_memories_unverified_desktop.png), [`m5_review_confirm_desktop.png`](docs/screenshots/m5_review_confirm_desktop.png) |
| Kubernetes scaling (1 node → 3 nodes for 6 api-service replicas → back to 1) | [`docs/examples/k8s_scaling.log`](docs/examples/k8s_scaling.log), recorded by `make k8s-scale-demo` on 2026-12-10 |
| Coverage per suite | [Testing](#testing); the CI run page shows the same table once Actions runs again |
| CI, CD and retrain runs on GitHub | none yet: Actions is blocked by a billing issue ([Known issues](#known-issues-and-limitations)) |

**Milestone 4** (local `make run` in mock mode, synthetic families only; how to reproduce each
one: [`docs/screenshots/README.md`](docs/screenshots/README.md)):

| View | Desktop | Phone |
|---|---|---|
| Upload with consent | [`m4_upload_desktop.png`](docs/screenshots/m4_upload_desktop.png) | [`m4_upload_phone.png`](docs/screenshots/m4_upload_phone.png) |
| Review | [`m4_review_desktop.png`](docs/screenshots/m4_review_desktop.png) | [`m4_review_phone.png`](docs/screenshots/m4_review_phone.png) |
| Memories | [`m4_memories_desktop.png`](docs/screenshots/m4_memories_desktop.png) | [`m4_memories_phone.png`](docs/screenshots/m4_memories_phone.png), [sheet](docs/screenshots/m4_memories_sheet_phone.png) |
| Ask with citations | [`m4_ask_desktop.png`](docs/screenshots/m4_ask_desktop.png), [citation opened](docs/screenshots/m4_ask_citation_desktop.png), [dark](docs/screenshots/m4_ask_dark_desktop.png) | [`m4_ask_phone.png`](docs/screenshots/m4_ask_phone.png) |
| Search | [`m4_search_desktop.png`](docs/screenshots/m4_search_desktop.png) | [`m4_search_phone.png`](docs/screenshots/m4_search_phone.png) |
| Session | [`m4_session_desktop.png`](docs/screenshots/m4_session_desktop.png) | [`m4_session_phone.png`](docs/screenshots/m4_session_phone.png) |
| Progress | [`m4_progress_desktop.png`](docs/screenshots/m4_progress_desktop.png), [dark](docs/screenshots/m4_progress_dark_desktop.png) | [`m4_progress_phone.png`](docs/screenshots/m4_progress_phone.png), [memory history](docs/screenshots/m4_progress_history_phone.png) |
| Schedule | [`m4_schedule_desktop.png`](docs/screenshots/m4_schedule_desktop.png) | [`m4_schedule_phone.png`](docs/screenshots/m4_schedule_phone.png), [dark](docs/screenshots/m4_schedule_dark_phone.png) |

| Evidence | Link |
|---|---|
| CI run page with the test and coverage summary | [`m4_ci_run.png`](docs/screenshots/m4_ci_run.png): [green CI run on `4129f21`](https://github.com/raadhayp/ac215_Reminisce/actions/runs/47227629717), all 16 jobs, with the tests and coverage table the summary job writes to the run page. The first CI run on GitHub failed and caught a Linux-only upload-folder permission bug, fixed in `847fcd0` |
| Playwright HTML report (artifact `playwright-report`) | [`m4_ci_playwright_report.png`](docs/screenshots/m4_ci_playwright_report.png): 22 of 22 passed (11 flows x desktop + phone) in CI |
| CD run to Cloud Run, Milestone 4 (deploy + smoke test; CD to GKE has not run on GitHub) | [`m4_cd_run.png`](docs/screenshots/m4_cd_run.png): [CD run on `4129f21`](https://github.com/raadhayp/ac215_Reminisce/actions/runs/47228316419) (build, migrate, deploy, smoke test) and the deployed recall-service serving the MLP; [first CD run](https://github.com/raadhayp/ac215_Reminisce/actions/runs/46816708140) (build, migrate, deploy, smoke test, all green; keyless via Workload Identity Federation); [automatic CD run](https://github.com/raadhayp/ac215_Reminisce/actions/runs/46820994666) started by a green CI run (`workflow_run`) |
| The app on Cloud Run after CD | [`m4_cloud_session_desktop.png`](docs/screenshots/m4_cloud_session_desktop.png) (an adaptive session; the served MLP gives the predicted chance), [`m4_cloud_ask_phone.png`](docs/screenshots/m4_cloud_ask_phone.png), [`m4_cloud_memories_desktop.png`](docs/screenshots/m4_cloud_memories_desktop.png); monitoring: [`m4_cloud_monitoring.png`](docs/screenshots/m4_cloud_monitoring.png) |
| W&B v2-vs-v3 comparison | [`docs/examples/experiments_v2_v3.md`](docs/examples/experiments_v2_v3.md) (every v3 run links to W&B). The W&B project is private, so there is no public report; the comparison tables and figures are committed in that page |

**Milestone 3 and 2:**

| Screenshot | What it shows |
|---|---|
| [`m3_wandb_run.png`](docs/screenshots/m3_wandb_run.png) | W&B run 45xet5bd overview: the pipeline's training run, its command and hardware |
| [`m3_wandb_experiments.png`](docs/screenshots/m3_wandb_experiments.png) | The W&B project run table: 77 runs grouped E1–E5, final, train |
| [`m3_curl_cloud.png`](docs/screenshots/m3_curl_cloud.png) | `make smoke-cloud` against Cloud Run: `/health`, `/model` with production v18, `/predict`, adaptive next-cue |
| [`app_running.png`](docs/screenshots/app_running.png) | Memory Graph tab (Milestone 2): memories, people, fact badges, the data version in the footer |
| [`app_search.png`](docs/screenshots/app_search.png) | Search tab (Milestone 2): ranked results with cosine scores and the retrieved chunk text |
| [`docker_compose_ps.png`](docs/screenshots/docker_compose_ps.png) | `docker compose ps -a` after `make run` (Milestone 2) |

Other evidence: pipeline logs in [`docs/examples/logs/`](docs/examples/logs/), Milestone 3
results in [`docs/m3_results.md`](docs/m3_results.md).

---

## Known issues and limitations

Open items we know about at the end of Milestone 5 (December 15, 2026), so nobody has to find them. Reminisce is not a medical device: it makes no diagnosis and measures no cognitive score.

| Area | Issue | Plan |
|---|---|---|
| CI/CD | GitHub Actions on our repository is blocked by an account billing issue, so CI has not run on `milestone5` (the last green CI run is Milestone 4's), and CD to GKE and `retrain.yml` have never run on GitHub; there is no run to show for them. `main` did not exist when they were written. Their steps were run from a laptop instead (`make deploy STEP=build`, `make k8s-up`, `make k8s-smoke`, `make pipeline-run`), and every suite passes locally ([Testing](#testing)) | fix billing, make `main` the default branch, merge `milestone5` through a pull request, and record the first CI, CD and retrain runs |
| CI/CD | `retrain.yml` trains on the inputs recorded in `gs://<bucket>/datasets/sim-inputs/latest.json`; `make data-push` (or `make synth-push`) must run once to write that file before the workflow can run | run `make data-push` once with cloud credentials |
| Deployment | The HTTPS name `<ip>.sslip.io` depends on sslip.io, a third-party DNS service, for the managed certificate; if it is down, the name does not resolve | a domain of our own (the Pulumi program takes one in place of sslip.io) |
| Deployment | The cloud deployment (GKE, Cloud SQL, Cloud Run) is offline since Dec 15 because a Google Cloud billing problem suspended the project, so there is no live URL; GKE costs money while it exists, unlike Cloud Run, which scales to zero | `make k8s-up` recreates it ([Live deployment](#live-deployment)) |
| Deployment | The Cloud Run fallback runs the code of its last `make deploy` (Milestone 4 unless redeployed), with no login; CD does not update it. It shares the Cloud SQL database with GKE, so a private family created through the GKE app would be visible to anyone through the Milestone 4 Cloud Run app | redeploy it at the current commit, or delete its services, before private families exist in the cloud ([`docs/deployment.md`](docs/deployment.md#cloud-run-deployment--fallback)) |
| Deployment | No GKE screenshots: the evidence for the cluster is the recorded scaling log and the deploy scripts, not the Console | take `m5_gke_workloads.png` when the cluster is next up ([`docs/screenshots/README.md`](docs/screenshots/README.md)) |
| Uploads | Uploads are off on the public cloud demo by design (`PUBLIC_DEMO_UPLOADS` unset): sign-up is open, so anyone could otherwise store photos of real people. Real data stays out of the cloud (`REAL_IN_CLOUD=false`) | turn on only with consent, retention and abuse limits in place |
| Monitoring | The dashboard, the 5xx alert and the request metrics cover Cloud Run, not GKE | GKE request metrics and an alert on the Ingress |
| Security | IAM is not fully least-privilege: CD's `reminisce-deploy` account holds Kubernetes Engine Admin on the project and can administer `reminisce-run`'s IAM, so that `pulumi up` can create the cluster and the Workload Identity binding | narrower custom roles once the deployment stops changing |
| Security | No Kubernetes NetworkPolicies (they need Dataplane V2 or Calico on the cluster); only the frontend is exposed. recall-service and the trainer load sklearn models with joblib, which runs code from the file, so write access to our bucket or W&B project means code execution there | NetworkPolicies on a cluster with enforcement; a non-executable model format |
| Accounts | No password reset, e-mail verification or invitation e-mails (they need an e-mail sender); a member must already have an account before the owner adds them | an e-mail provider |
| Cloud demo | The cloud runs in mock mode with no OpenAI key: Ask replays recorded answers for the suggested questions and gives a template answer (the top memories and their verified facts) for anything else | a key in Secret Manager, with a cost cap |
| Model | The recall model is trained and tested on simulated people only, so every model number holds under our simulator's assumptions (three forgetting rules, a spacing effect, hint benefits) | calibrate on real sessions as they accumulate |
| Model | The per-memory trajectory target is not met (correlation 0.172 vs 0.5), and recent memories are under-predicted (−0.050) | modelling work beyond the course |
| Model | The adaptive policy's gain is tiny on v3 (+0.002 composite [+0.001, +0.003]), and its default (selection only, start at the open prompt) was chosen after seeing the M3 comparison, so it still needs confirming on fresh data | confirm on new simulated people and real sessions |
| Model | The train/validation split is by hashed order, so adding families moves some old training families into validation; the M4 gate comparison flattered the old logistic model (the MLP still won) | a fixed-threshold hash split |
| Model | Calibration on real data is open: the M3 logistic model (mean p 0.512) and the simulator (0.44) both under-predict the pilot's real unaided recall (1.0); the MLP has not been scored on the follow-up. Drift monitoring is not built (our TF agreed neither was required for M5) | calibrate when more real sessions exist |
| Data | The follow-up rows (`data-v4`) were scored by two models with a rubric cross-check; no person reviewed them | a human pass over the 50 rows; wave 3 reviewed by a person |
| Data | The real data is small (10 healthy young adults, 50 memories, 50 follow-up cues, all recalled unaided), so it is a sanity check, not an evaluation; v3's 299 generated families have placeholder photos and silent voice notes, so the perception models were exercised at scale only on v2 (30 families) and the pilot | more real families; real media for a v3 subset |
| Review | Two memories decided "same memory" are recorded but not merged: a merge would join two recall histories ([why](docs/decisions_m4.md#acting-on-review-decisions)) | linking in three bands, recalibrated from decisions |
| Ask | The score floor (0.62) has a thin margin on the seed families (lowest memory question 0.630, highest unrelated 0.611); one unrelated question still retrieves a memory | recalibrate if the embedding model or chunk template changes |
| Calibration | Threshold calibration on generated families runs on stub processor outputs (no recorded responses for them) | re-run with recorded responses |

---

## Design decisions and security

- **Decisions.** Milestone 5 decisions (Pulumi, GKE, HTTPS, CD, retraining, login): [`docs/decisions_m5.md`](docs/decisions_m5.md). Milestone 4 decisions, one line each with alternatives: [`docs/decisions_m4.md`](docs/decisions_m4.md). Milestone 3 decisions, one line each with alternatives: [`docs/decisions_m3.md`](docs/decisions_m3.md). Milestone 2 decisions (pgvector instead of ChromaDB, one memory = one chunk, verified facts only from families, the 0.94 event-match threshold, and more): [`docs/architecture.md`](docs/architecture.md#design-decisions-milestone-2).
- **Secrets.** Nothing secret is committed. Locally the OpenAI key comes from `.env` and is only needed with `MOCK_MODELS=false`. On GKE, Cloud Run and Vertex AI there is no key file: each runs as its own service account (`reminisce-run` through Workload Identity on GKE, `reminisce-train`), and secrets come from Secret Manager. CD signs in through Workload Identity Federation; the Pulumi state's passphrase is in Secret Manager. The cloud runs in mock mode and holds no OpenAI key.
- **Exposure.** Locally every host port is bound to `127.0.0.1` only. On GKE only the frontend is reachable from outside (HTTPS, HTTP redirected), and the pods run non-root with no Linux capabilities and the RuntimeDefault seccomp profile. On Cloud Run, `frontend`, `api-service` and `recall-service` are public with synthetic data only and uploads off; `data-processor` requires IAM.
- **Accounts.** scrypt password hashes, server-side sessions (only a token hash stored), HttpOnly SameSite=Lax cookies, an `Origin` check on writes, login throttling, and 404 for private families a caller cannot see: [Accounts and private families](#accounts-and-private-families).
- **Uploads.** Type and size checks, photos re-encoded from pixels only, files stored by content hash.
- **Model files.** recall-service and the trainer load sklearn models with joblib, which runs code from the file. They load only from our private bucket and W&B project, so anyone with write access there can run code in those services.
- Full details (credentials, uploads, nginx headers, dependency audit, non-root containers): [`docs/architecture.md`](docs/architecture.md#credentials-and-security). Cloud identity and access: [`docs/deployment.md`](docs/deployment.md). What is logged and monitored: [`docs/monitoring.md`](docs/monitoring.md).

---

## Repository layout

```
db/init.sql, db/migrations/  schema (the memory graph) + idempotent M4 and M5 migrations (m5.sql: accounts)
src/common/                  shared package: config, db, logging, embeddings, schemas, storage,
                             features, policy, scoring, chunks
src/data-collector/          one-shot ingestion job, intake.py (real-memory intake CLI),
                             followup*.py (follow-up transcription, scoring, loading)
src/synthetic-generator/     synthetic dataset generator (CLI)
configs/synthetic/           generator configs: v3.yaml (300), v2.yaml (30), ci.yaml (2 families)
src/data-processor/          models.py + steps/{transcribe,describe,extract,resolve,link,photo_hash,
                             media_check,chunk}.py
src/api-service/             FastAPI app: one router per area (auth, uploads, review, media_flags, retrieval,
                             sessions, adaptive, clinician, schedule, chat); deps.py: who may see a family
src/frontend/                React + Vite + nginx: src/tabs (one per view), src/components,
                             Vitest tests next to the code, e2e/ (Playwright)
src/session-simulator/       simulated sessions from ground truth (M3)
src/model-training/          recall model trainer, experiments, evaluation, Vertex job (M3)
src/model-deploy/            recall-service (M3)
src/ml-workflow/             Vertex AI pipeline (M3)
src/deployment/              GCP scripts: bootstrap, Cloud SQL, Cloud Run deploy, GKE (k8s.sh, gke_setup.sh),
                             monitoring, CI/CD setup, teardown
src/deployment/pulumi/       Pulumi program (Python): GKE cluster, node pool, workloads, Ingress (M5)
models/release/recall/       a small committed copy of the selected model (served locally)
data/                        seed set, ground truth, caches, real_template (generated + real data via DVC)
tests/system/                HTTP system tests against the running stack (M4)
.github/workflows/           ci.yml (every push and PR), cd.yml (GKE deploy after CI on main), retrain.yml
.pre-commit-config.yaml      pre-commit hooks (make hooks)
scripts/                     retrieval demo, link check, pre-commit test runner, CI summary, follow-up evaluation, media-check report, sample export, repro check, threshold calibration,
                             duplicate-candidate report, CI helpers (generated-ingest check, batch wait)
docs/                        architecture, data versioning, synthetic data, collection kit, evidence
```

---

## Next steps

Future work beyond the course:

- **Real families, safely.** Turn on cloud uploads for private families once consent, retention and abuse limits are in place, so participants can contribute from their own phones.
- **Real recall data.** Wave 3 of the follow-up as an A/B test of protocol variants, reviewed by a person; then calibrate the recall model and the simulator on real sessions (both under-predict the pilot's unaided recall).
- **Better per-memory predictions.** Work on the per-memory trajectory target and recent-memory calibration; a fixed-threshold hash split so comparisons across data versions stay fair.
- **Linking in three bands** (auto-link, ask the family, keep separate), recalibrated from Review decisions, so "same memory" decisions can merge memories.
- **Operations.** A domain of our own instead of sslip.io; monitoring and alerts for GKE; drift monitoring on predicted p; narrower IAM roles for CD; retire the Cloud Run fallback.
- **Method checks.** The LLM-from-history baseline and the Duolingo method check.

---

## Milestone history

### Plan at the end of Milestone 4, and what happened

| Planned for Milestone 5 | Outcome |
|---|---|
| Kubernetes (GKE) with manual scaling; CD from `main` to Kubernetes | done ([Deploying to Kubernetes](#deploying-to-kubernetes-gke)); CD configured, not yet run on GitHub |
| Coverage gate at 70% | raised to 80% on every Python suite, the Pulumi program and the frontend |
| Login and per-family accounts, so participants can upload through the cloud app | accounts and private families done; cloud uploads left off on the public demo by design |
| Retraining triggered by new data, gated by the same rule | `retrain.yml` (configured, not yet run on GitHub) |
| Drift monitoring on predicted p; calibrate on real data | not done; not required for M5 (TF, 12/04) |
| Linking in three bands; wave 3 of the follow-up; method checks | not done; in [Next steps](#next-steps) |

### Milestone 4 at a glance

- **A redesigned, mobile-first frontend** with two roles: *Family* (Upload, Review, Memories, Ask, Search) and *Sessions* (Session, Progress, Schedule); light and dark themes; 0 axe violations: [Screenshots](#evidence), [`docs/design_frontend.md`](docs/design_frontend.md).
- **Ask**, a chat-style view: answers come only from the family's memories, cite them, and open the cited memory; a recorded or template answer when no model may be called: [`docs/api.md`](docs/api.md#ask-grounded-questions-with-citations).
- **Review**: family members confirm or reject what the models suggested; a confirmation becomes a verified fact credited to them, and the reviewer can undo it; an unknown name can be merged into someone already listed; a voice note marked as the wrong photo is detached from that memory; duplicate memories and disagreements are listed for a decision: [`docs/api.md`](docs/api.md#family-review-and-upload-consent).
- **Progress and Schedule** for caregivers and clinicians: a report card per practice session, memory by memory, and a suggested next session from spacing, coverage and the recall model: [`docs/api.md`](docs/api.md#practice-progress-and-scheduling).
- **Tests, CI and CD**: unit, integration and system tests for the API and the frontend (Playwright on desktop and phone with an accessibility check), a 50% coverage gate per service, and deploy to Cloud Run after CI passes: [Testing](#testing), [`docs/testing.md`](docs/testing.md).
- **10× synthetic data** (v3: 299 families) written by three LLM providers with a persona engine, and the experiments rerun on 332 simulated people: the selected recall model changed from logistic regression to an MLP: [`docs/synthetic_data.md`](docs/synthetic_data.md), [`docs/examples/experiments_v2_v3.md`](docs/examples/experiments_v2_v3.md).
- **Real follow-up sessions**: the 10-person pilot saw their photos again after 18–21 days; a justified protocol, a local scoring pipeline, and rows scored by two models with a rubric cross-check (not human-reviewed): [`docs/collection/followup_protocol_variants.md`](docs/collection/followup_protocol_variants.md), [`docs/collection/followup_results.md`](docs/collection/followup_results.md).
- **Bug fixes** for every confirmed bug from the end of Milestone 3, plus consent on app uploads and a photo/voice mismatch check: [`docs/decisions_m4.md`](docs/decisions_m4.md).

### Milestone 4 requirements checklist

Every item in the Milestone 4 spec and every request from our TF, and where it is.

| Requirement | Source | How we met it | Where |
|---|---|---|---|
| Design doc: UI mock-ups / wireframes from MS1/MS2 plus the primary user flows | spec, deliverable 1 | M1 mock-up, M2 and M4 screenshots side by side; three flows step by step, each step with its API call | [`docs/design.md` §2](docs/design.md#2-users-and-primary-flows) |
| Design doc: solution architecture | spec | component diagram + responsibilities table | [§3](docs/design.md#3-solution-architecture) |
| Design doc: technical architecture (technologies, frameworks, patterns) | spec | technology-and-why table; patterns: pure steps, provenance layer, mock/replay, fallback, shared feature/scoring code | [§4](docs/design.md#4-technical-architecture) |
| Design doc: data-flow diagram (ingestion → preprocessing → model/inference → API → frontend) | spec | mermaid data-flow diagram | [§5](docs/design.md#5-data-flow-diagram) |
| Design doc: sequence diagram for a primary flow | spec | four: upload → processor → graph; adaptive cue → recall-service → fallback; Ask → retrieval → LLM → citations; CD deploy | [§6](docs/design.md#6-sequence-diagrams) |
| Design doc: API contract summary | spec | every route with method, request and response; OpenAPI at `/docs` | [§7](docs/design.md#7-api-contract-summary), [`docs/api.md`](docs/api.md) |
| Design doc: code organization separating frontend, backend and data science | spec | `src/frontend`, backend services, data-science services, one shared package | [§13](docs/design.md#13-code-organization), [Repository layout](#repository-layout) |
| A 5–15 page design document | TF, 11/20 | about 13 pages | [`docs/design.md`](docs/design.md) |
| One unified story (brain health across the spectrum; healthy baseline; dementia as motivation) | TF, 11/20 | the opening of the design doc and of this README | [§1](docs/design.md#1-problem-and-one-story) |
| Why the data is hard to get; how it was synthesized and matched; model selection | TF, 11/20 | | [§8](docs/design.md#8-why-the-data-is-hard-to-get), [§9](docs/design.md#9-how-the-data-was-synthesized-and-matched), [§10](docs/design.md#10-model-selection) |
| Frontend connected to the API, end to end, running locally | spec, objective 2 | every view calls the API through nginx `/api`; the browser tests drive it | [`src/frontend/`](src/frontend/), [Screenshots](#evidence) |
| LLM track: chat-style interface with typed responses and citations | spec, objective 2 | Ask: input box, suggested questions, answer with "Memories used" citations that open the memory; typed (not streamed) answers | [`m4_ask_desktop.png`](docs/screenshots/m4_ask_desktop.png), [`src/frontend/src/tabs/AskTab.jsx`](src/frontend/src/tabs/AskTab.jsx) |
| Usability: clean responsive layout (desktop required, mobile optional) | spec | mobile first: bottom tab bar under 1000px, side navigation above; checked at 375, 768 and 1440px | [`docs/design_frontend.md`](docs/design_frontend.md) |
| Loading indicators; visible error and empty states | spec | `Skeleton` and busy buttons; `ErrorState` with retry; `Empty` with a next step, in every data view (unit-tested) | [`src/frontend/src/components/States.jsx`](src/frontend/src/components/States.jsx) |
| Screenshot or short demo of the frontend talking to the API | spec | 22 screenshots (every view, phone + desktop, dark mode); the demo path in the slides | [Evidence](#evidence), [`docs/screenshots/`](docs/screenshots/README.md) |
| README: components, setup, usage | spec, deliverable 2 | this file | [Quick start](#quick-start-no-api-key-needed), [Architecture](#architecture) |
| Frontend containerized with the API and the earlier services | spec | `src/frontend/Dockerfile` (Vite build → nginx) in `docker-compose.yml` | [Services](#services) |
| Frontend at a documented local URL, API at its port | spec | http://localhost:3000 and http://localhost:8000 (`/docs`) | [Quick start](#quick-start-no-api-key-needed) |
| Deployment-ready: one command, frontend↔backend locally, no manual configuration | spec, overview | `make setup && make run` (mock mode, no key) | [Quick start](#quick-start-no-api-key-needed) |
| CI: build and lint on every push or PR (GitHub Actions) | spec, deliverable 3 | jobs `lint` (ruff), `frontend` (ESLint + build), `docker` (every image) | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) |
| CI: unit, integration and system tests with results reported | spec | `test` (9 Python services vs Postgres), `frontend` (Vitest), `e2e` (Playwright + HTTP system tests on the compose stack), `generated-e2e`; JUnit for every suite; a summary table on the run page | [`docs/testing.md`](docs/testing.md#ci) |
| Unit tests | spec, deliverable 4 | 422 Python tests across 9 services, 125 Vitest tests | [Testing](#testing) |
| Integration tests | spec | API routes through `TestClient` against a real Postgres + pgvector; full processor ingest; model trained and served | [`docs/testing.md`](docs/testing.md#suites) |
| System tests covering user flows | spec | 11 browser flows × desktop and phone (upload, review, memories, search, Ask, sessions, schedule, progress) and 6 HTTP flows | [`src/frontend/e2e/`](src/frontend/e2e/), [`tests/system/`](tests/system/) |
| Unit and end-to-end tests for both the API and the frontend | spec, objective 4 | API: pytest + HTTP system tests; frontend: Vitest + Playwright | [Testing](#testing) |
| Coverage reports in CI, at least 50% on API and backend | spec | `--cov-fail-under=50` per service; api-service 98%, all backend services 69–99%; frontend 97.0% | [Testing](#testing) |
| Test documentation: tools and how to run tests manually | spec, deliverable 5 | strategy, suites, tools, commands, CI and CD | [`docs/testing.md`](docs/testing.md) |
| Contributor view and clinician/caregiver view | TF, 11/20 | role switch: Family (contributor) and Sessions (session, progress, schedule) | [`m4_review_desktop.png`](docs/screenshots/m4_review_desktop.png), [`m4_progress_desktop.png`](docs/screenshots/m4_progress_desktop.png) |
| Basic scheduling | TF, 11/20 | Schedule view: suggested date, memories due with reasons, plan / start / done / cancel | [`m4_schedule_desktop.png`](docs/screenshots/m4_schedule_desktop.png) |
| CD pulled into M4 (deploy on merge) | TF, 11/20 | `cd.yml`: after CI passes on `milestone4`, deploy to Cloud Run via Workload Identity Federation, then a smoke test | [Milestone 4 CI and CD](#milestone-4-ci-and-cd-cloud-run), [`.github/workflows/cd.yml`](.github/workflows/cd.yml) |
| A family review flow for unverified facts and duplicates | promised at M2 | Review view + API | [`docs/api.md`](docs/api.md#family-review-and-upload-consent) |
| Show the complete user experience | M3 feedback | three flows in the design doc, the demo path in the slides | [§2](docs/design.md#2-users-and-primary-flows) |
| Slides for the 15-minute presentation | spec, evaluation | slide-by-slide content, demo script and a Q&A crib | [`docs/m4_slides_content.md`](docs/m4_slides_content.md) |

### Milestone 3 feedback addressed

| Feedback | What changed | Where |
|---|---|---|
| Scale the synthetic data about 10×, with writers other than GPT | v3: 299 families (10× v2; 1 of 300 dropped by the checks), text written by OpenAI, Anthropic and Google models ($1.37), a persona per uploader; 332 simulated people, 403,264 simulated cues; E1–E5 rerun, E3 as four parallel Vertex AI jobs; the selected model changed to an MLP | [`docs/synthetic_data.md`](docs/synthetic_data.md), [`docs/examples/experiments_v2_v3.md`](docs/examples/experiments_v2_v3.md) |
| Run the follow-up sessions | 10 pilot participants re-cued after 18–21 days; protocol justified against five variants with a wave-3 A/B plan; local transcription, a first scoring pass, a blind second-model pass and rubric adjudication (no human review) | [`docs/collection/`](docs/collection/followup_results.md) |
| Show the W&B results | v2-vs-v3 comparison page and the W&B project; a W&B slide | [`docs/examples/experiments_v2_v3.md`](docs/examples/experiments_v2_v3.md), [W&B](#the-recall-model) |
| Show how the frontend connects to the models | each view's API call and model path, in the design doc and the demo | [`docs/design.md` §2 and §6](docs/design.md#6-sequence-diagrams) |
| Logging and monitoring | two new log-based metrics for Ask; the monitoring slide | [`docs/monitoring.md`](docs/monitoring.md) |
| Concise answers in Q&A | a two-sentence crib for about 25 likely questions | [`docs/m4_slides_content.md`](docs/m4_slides_content.md#qa-crib-two-sentences-each) |

### Milestone 4 CI and CD (Cloud Run)

- **CI** ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs on every push and pull
  request: lint, the 9 Python suites against Postgres with JUnit and a **50% line-coverage
  gate per service**, the frontend (ESLint, Vitest with coverage, build), every Docker image,
  the generated-dataset ingest, and the browser + HTTP system tests on the full compose stack
  in mock mode. A summary table of tests and coverage per suite goes on the run page.
- **CD** ([`.github/workflows/cd.yml`](.github/workflows/cd.yml)) runs when CI succeeds on a
  push to `milestone4` (or by hand: `gh workflow run cd.yml --ref milestone4`). It signs in
  with Workload Identity Federation (no key file), builds and pushes images tagged with the
  commit, applies database migrations, deploys the Cloud Run services and runs the smoke test.
- **One-time setup:** `make cicd-setup` creates the Workload Identity pool and provider
  (accepting only this repository's `cd.yml` on the deploy branch) and the `reminisce-deploy`
  service account; `make cicd-setup ARGS=--set-gh-vars` also sets the repository variables.
  It prints every IAM change, is safe to re-run, and `make cloud-teardown` removes it.
- **The default branch.** GitHub runs `workflow_run` workflows from the repository's default
  branch, so `milestone4` is the default branch and CD fires automatically after every green
  CI run on it (in Milestone 5 the default moves to `main`). The push that created the branch,
  before it became the default, was deployed once by hand with the `gh workflow run` command above.
- **Manual path** (same steps from a laptop): `make deploy STEP=build`, `make deploy STEP=migrate`,
  `make deploy STEP=services`, then `make smoke-cloud`.

### Milestone 3 at a glance

- A **recall model** that predicts unaided recall, selected by a rule written before the experiments ran: [The recall model](#the-recall-model).
- **Experiments in Weights & Biases**, E1–E5, plus training on **Vertex AI** (a custom job and a pipeline): [Advanced training workflows](#advanced-training-workflows), [ML workflows](#ml-workflows).
- An **evaluation framework** and an adaptive session policy; the pre-registered policy lost, and the default changed post hoc: [Evaluation](#evaluation).
- The whole app on **Cloud Run** with Cloud SQL, public with synthetic data only: [Live deployment](#live-deployment), [Serverless deployment](#serverless-deployment).
- **Monitoring** in Cloud Logging and Cloud Monitoring, and a **model registry** in W&B and Vertex AI: [Production monitoring](#production-monitoring), [Model registry](#model-registry).
- A **real pilot**: 10 people, 50 memories (`data-v3`), kept out of the cloud: [Data](#data).

### Milestone 3 requirements checklist

| Spec item | How we met it | Where |
|---|---|---|
| Experiment tracking with W&B | 77 runs in project `raadhaypatel-work/reminisce-recall`. Every run logs config, data version, git commit, metrics, calibration plot, feature weights and the model artifact (`src/model-training/trainer/tracking.py`) | [Advanced training workflows](#advanced-training-workflows), [The recall model](#the-recall-model) |
| Serverless training on Vertex AI, reproducible | `make train-vertex` creates a custom job from a committed config; the image is tagged with the git commit and the dataset carries a version ID | [`src/model-training/vertex/job.yaml`](src/model-training/vertex/job.yaml), [Advanced training workflows](#advanced-training-workflows) |
| Multi-GPU training | Not applicable: a linear model on ~23k training rows trains in seconds on one CPU, and no model family uses a GPU | [Advanced training workflows](#advanced-training-workflows) |
| Model and API on Cloud Run | Four Cloud Run services and three Cloud Run jobs, deployed by `make deploy` | [Live deployment](#live-deployment), [Serverless deployment](#serverless-deployment) |
| Vertex AI pipeline (preprocess, train, evaluate) | `simulate → featurize → train → evaluate → register` in [`src/ml-workflow/`](src/ml-workflow/); run `reminisce-recall-20261111232249` succeeded | [ML workflows](#ml-workflows) |
| Monitoring with Cloud Logging | JSON logs Cloud Logging reads natively, four log-based metrics, dashboard "Reminisce (M3)", one alert | [Production monitoring](#production-monitoring), [`docs/monitoring.md`](docs/monitoring.md) |
| Working API exposing predictions, documented and tested | recall-service `/predict` and `/model`; api-service adaptive endpoints; OpenAPI at `/docs`; tests in CI | [API](#api), [`docs/api.md`](docs/api.md) |
| README how-tos, M3 additions highlighted | This README: [Milestone 3 at a glance](#milestone-3-at-a-glance), [MLOps how-tos](#mlops-how-tos), [Milestone 3 changes in detail](#milestone-3-changes-in-detail) | this file |
| Evidence screenshots | W&B run, W&B run table, `make smoke-cloud` against Cloud Run, plus the Milestone 2 ones | [Evidence](#evidence) |
| Model registry (TF ask) | W&B artifacts `recall-logistic` (M3) and `recall-mlp` (M4, production) with `candidate` / `production` aliases set only by the pipeline's gate; the production model is also in the Vertex AI Model Registry | [Model registry](#model-registry) |

### Recall model details (Milestone 3)

**What it predicts.** The probability that a person recalls a memory **unaided** (at hint level 0) if we cue it now. Label: 1 if a cue that started at hint 0 ended `unaided`. Cues that started at a higher hint carry no unaided label.

**Features** (one function, `reminisce_common/features.py`, used by both training and serving, so the model sees the same features in both):

| Group | Features |
|---|---|
| counts | `bias`, `sqrt_unaided`, `sqrt_hinted`, `sqrt_missed` (past outcomes for this memory) |
| memory | `memory_age_decades`, `lp_childhood`, `lp_young_adult`, `lp_midlife`, `lp_recent`, `emotional_weight`, `sqrt_verified_facts`, `has_conflict`, `n_people`, `has_voice_note` |
| graph | `connectivity` (how many other memories share a person) |
| hints | `last_hint_level` |
| time | `delta_days` (days since last cue; 30 for a never-cued memory); the tabular models get `log_delta_days` |

That is 17 inputs for the logistic model (16 from `features.py` plus `log_delta_days`). The data is split **by family** 60/20/20, so test people are never seen in training.

**Experiments** (all in W&B, results in [`docs/examples/experiments.md`](docs/examples/experiments.md)):

| | Question | Result |
|---|---|---|
| E1 | Which model family? Constant, per-memory rate, logistic regression, LightGBM, MLP, half-life regression (HLR, written in numpy) | Logistic 0.665 / MLP 0.666 / LightGBM 0.651 validation AUC; per-memory 0.621; HLR ECE 0.120 |
| E2 | Which features matter? | Logistic log-loss: counts only 0.634 → + memory features 0.627 → + graph connectivity 0.625 → + last hint level 0.625. Connectivity helps a little: 0.6269 → 0.6252 |
| E3 | Tuning, 41 grid-sweep runs | Best log-loss: LightGBM 0.6204, MLP 0.6226, logistic 0.6247, HLR 0.6878 |
| E4 | Wrong forgetting assumptions (train on exponential families only) | Logistic keeps its calibration on power-law families (ECE 0.013), loses some on retrograde-gradient ones (0.061); HLR is miscalibrated everywhere (ECE 0.09–0.15) |
| E5 | More data | Logistic validation AUC: 25% of training families 0.637 → 50% 0.660 → 100% 0.664. Gains flatten after half the families |

**W&B run count.** The project [`raadhaypatel-work/reminisce-recall`](https://forge.coreweave.com/wandb/raadhaypatel-work/reminisce-recall) has 77 runs: 73 experiment runs (E1–E5, including the 41 sweep runs in E3), the final test run, and 3 training runs (a local HLR smoke run, the Vertex custom job [9woze0uo](https://forge.coreweave.com/wandb/raadhaypatel-work/reminisce-recall/runs/9woze0uo), and the pipeline's [45xet5bd](https://forge.coreweave.com/wandb/raadhaypatel-work/reminisce-recall/runs/45xet5bd)).

**Selection rule** ([`docs/model_selection.md`](docs/model_selection.md), committed before E1–E3 ran): lowest validation log-loss among each family's best tuned run; ECE at most 0.05; within 0.005, the simpler model wins (HLR < logistic < MLP < LightGBM); the winner must beat the per-memory rate on AUC.

**Chosen in M3: logistic regression (C = 0.001)** (replaced by an MLP in M4, see [The recall model](#the-recall-model)). LightGBM had the lowest log-loss, but logistic is within 0.005 of it and simpler. HLR failed the calibration gate (validation ECE 0.099 for its best tuned run, 0.120 untuned): its curve predicts near-certain recall right after a review, while simulated people level off below 1. Logistic beats the per-memory rate on validation AUC (0.664 vs 0.621).

**Test set, scored once:** AUC 0.633, log-loss 0.667, ECE 0.041 (8,612 cues). The simulator's own hidden probability scores AUC 0.725 on the same cues, so that is the most any model could reach.

### Evaluation details (Milestone 3)

The framework is in `src/model-training/trainer/evaluate.py` and described in [`docs/evaluation_plan.md`](docs/evaluation_plan.md#milestone-3-the-scoring-framework). Every number below is from [`docs/m3_results.md`](docs/m3_results.md).

#### Scoring one session (Milestone 3)

A report card per session: recall credit (unaided 1.0, hint 1 = 0.67, hint 2 = 0.33, hint 3 = 0.1, missed 0), hint cost, resonance shares, median latency, failed attempts, coverage, and a composite (0.6 × recall credit + 0.2 × high-resonance share + 0.2 × (1 − hint cost / 4); 0 if coverage is broken). Example (simulated `fam-okafor`, 7 cues): recall credit 0.667, hint cost 1.14, unaided 43%, **composite 0.629** (0.610 and 0.648 under the two alternative weightings).

#### Scoring overall

Model quality: AUC, log-loss, Brier, ECE and a reliability curve on held-out families (above). Policy quality: adaptive vs. fixed-hint baseline vs. random on the same simulated people and seeds (14 held-out families × 10 seeds = 140 units, 30 sessions each), paired differences with bootstrap 95% CIs, by forgetting rule and by profile.

#### Policy results

| Policy | Composite | Unaided rate | Hint cost | Failed attempts per cue | Δ composite vs baseline |
|---|---|---|---|---|---|
| Fixed-hint baseline (M2) | 0.665 | 0.578 | 0.99 | 0.82 | — |
| Random | 0.657 | 0.577 | 0.99 | 0.81 | −0.008 [−0.011, −0.004] |
| Adaptive, pre-registered (start hint from p) | 0.374 | 0.002 | 2.15 | 0.14 | **−0.291 [−0.300, −0.282]** |
| Adaptive, selection only (start at hint 0); **now the default** | 0.676 | 0.587 | 0.95 | 0.79 | **+0.012 [+0.008, +0.015]** |

- **The pre-registered policy lost** (−0.291 [−0.300, −0.282]). We traced it to a conflict between the hint-start rule and the credit-based score: a cue that starts at a hint cannot earn full credit, and the model rarely predicts p ≥ 0.7, so almost every cue started with a hint.
- **Selection only** (the model picks the memory, every cue starts at the open prompt) wins overall, +0.012 [+0.008, +0.015], and is **now the default** (`ADAPTIVE_START_LEVELS=zero`, locally and on Cloud Run). **This switch is a post-hoc decision**, made after seeing the comparison, so the gain still needs confirming on fresh data.
- Its gain is not in every group. For power-law families (+0.005 [−0.001, +0.011]) and healthy-baseline people (−0.001 [−0.006, +0.003]) the CI includes 0.
- The hint-start variant stays available (`ADAPTIVE_START_LEVELS=spec`) because it cuts failed attempts per cue from 0.82 to 0.14, which the composite does not reward.

#### Limits of the evaluation

- Simulated people are not real people. The comparison measures behaviour under our simulator's assumptions (three forgetting rules, a spacing effect, hint benefits).
- (family, seed) units from one family are not independent, so the CIs are somewhat narrow.
- The 10-person pilot has no recall attempts yet. The follow-up session ([`docs/collection/followup_session.md`](docs/collection/followup_session.md)) produces the first real ones, as a sanity check rather than evidence.

### Milestone 2 feedback addressed

| Feedback | What changed | Where |
|---|---|---|
| Automate the synthetic data workflow | One command runs plan → write → media → truth → validate; each step also runs alone, from files to files, ready to be a Vertex AI component | `src/synthetic-generator/`, `make synth` |
| Expand dataset diversity | Config targets for 12 cultural backgrounds, homes in and outside the US, birth decades 1930s–2000s, 5 family structures, 12 themes, 4 life periods; stratified sampling hits them | `configs/synthetic/v2.yaml`, [`docs/synthetic_data.md`](docs/synthetic_data.md) |
| Systematic validation for quality and consistency | 11 checks (schema, consistency, narrative, life period, near-duplicates, isolation per family and per dataset, clinical wording, template collapse, coverage, hard cases); failing families are rewritten or dropped; `report.md` per dataset | `generator/checks.py`, [`docs/examples/synthetic_report_v2.md`](docs/examples/synthetic_report_v2.md) |
| Structured memory collection pipelines | Intake CLI replaces hand-edited YAML; it enforces consent and privacy and validates with the collector's own rules | `src/data-collector/intake.py`, [`docs/real_data_protocol.md`](docs/real_data_protocol.md) |
| Efficient data management, keep growing and organizing | Generated and real data side by side in GCS through DVC; per-dataset folders; a version ID that names every part loaded | [`docs/data_versioning.md`](docs/data_versioning.md) |
| TF: git is not the data repository | Only the 3 seed families (CI fixtures) stay in git; everything generated goes to DVC | `.gitignore`, `make synth-push` |
| TF: scale synthetic data now, line up ~10 real people | v2 config with 30 families (300 is one number). Real collection done: 10 participants, 50 memories with photo, description and voice, consented, ingested with real models and versioned as `data-v3`; a follow-up session protocol for real recall data | `configs/synthetic/`, [`docs/collection/`](docs/collection/), [`docs/examples/pilot_summary.md`](docs/examples/pilot_summary.md) |
| Q&A: "what if someone has no family?" | Generated data includes single-uploader and friends-only families | `structures` in `configs/synthetic/v2.yaml` |
| Q&A: "if you re-ingest, how do I know embeddings don't change?" | `make repro-check` ingests twice from an empty database and compares every chunk's text hash and embedding, and checks a committed baseline | `scripts/repro_check.py`, [`docs/examples/repro/`](docs/examples/repro/) |
| Q&A: "biggest weakness?" (threshold set from ~6 scores) | Labeled same-event and near-miss pairs measured with the processor's own code; the date rule tightened from the data; borderline pairs logged for families to label | `scripts/calibrate_threshold.py`, [`docs/examples/threshold_calibration.md`](docs/examples/threshold_calibration.md), [`docs/architecture.md`](docs/architecture.md#borderline-pairs-logged-not-acted-on) |
| Q&A: concise answers on scaling | A short crib of likely questions with two-sentence answers | [`docs/synthetic_data.md`](docs/synthetic_data.md#qa-notes-two-sentences-each) |

### Milestone 3 changes in detail

Milestone 3 had two parts: the Milestone 2 feedback fixes, then the recall model and the cloud.

**Part 1: Milestone 2 feedback fixes**

- **Synthetic data generator** (`src/synthetic-generator`, `make synth`): config-driven, seeded generation of families with photos, voice notes, labeled hard cases and hidden ground truth; 11 automatic quality checks with retries; a report per dataset. Details: [`docs/synthetic_data.md`](docs/synthetic_data.md).
- **Generated data lives in DVC, not git.** New layout under `data/{synthetic,ground_truth,cache}/generated/`; only the 3 hand-built seed families stay in git, as test fixtures. `SYNTHETIC_SETS=seed,generated` loads generated data; the default run is unchanged.
- **New data version ID**: `syn-<seed>+gen-<generated|none>+real-<real|none>`. See [`docs/data_versioning.md`](docs/data_versioning.md).
- **Real-memory intake CLI** (`make intake`): consent per item, HEIC to JPEG, EXIF/GPS stripping, duplicate checks, name-free status, one-command DVC publish. Participant kit and Ed recruiting post in [`docs/collection/`](docs/collection/).
- **Real pilot: 10 people, 50 memories (`data-v3`).** See [Data](#data). The planned follow-up session that turns it into recall data is in [`docs/collection/followup_session.md`](docs/collection/followup_session.md). Real data stays out of the cloud deployment.
- **Shared validator**: the file formats, consistency checks and life-period rule moved into `reminisce_common`, so the collector and the generator validate data the same way.
- **Schema**: `media_items.source` allows `generated`, and generated data has its own model-response cache (`data/cache/generated/`). Run `make clean` once to recreate the database.
- **CI**: the generator is in the test matrix, and a new job generates a small dataset and ingests it end to end with the real containers.
- **Reproducibility check** (`make repro-check`): ingests the seed set twice from scratch and fails if any chunk or embedding drifts. See [Reproducible ingestion](docs/architecture.md#reproducible-ingestion).
- **Threshold calibration** (`make calibrate`): precision and recall of the event-match threshold on labeled same-event and near-miss pairs, in [`docs/examples/threshold_calibration.md`](docs/examples/threshold_calibration.md). Similarity alone cannot separate them (same-event 0.864–0.974, near-miss 0.897–0.962), so the threshold stays at 0.94 and dates do the separating.
- **Stricter date rule for linking**: two dates that are both a year or finer must be within 1 year (was 2); decades keep 2. Near-miss false merges on the v2 (real-model run) pairs drop from 3/9 to 1/9, with 6/9 duplicates still linked; the 1992/1993 citizenship conflict still links and is flagged.
- **Same photo, two relatives**: the same file uploaded by another family member is now kept as their own account (it used to be dropped), and a perceptual hash links the same photo when dates are compatible.
- **Duplicate candidates**: unlinked pairs at or above 0.92 that share a person, or the same photo with distant dates, are logged to `duplicate_candidates`; families can review them through `GET`/`POST /families/{id}/duplicate-candidates`. Nothing acts on decisions yet; they are labeled data for M4.

**Part 2: the recall model and the cloud**

- **A recall model.** Six model families (constant, per-memory rate, logistic regression, LightGBM, MLP, half-life regression written out in numpy), one feature function shared by training and serving (`reminisce_common/features.py`), split by family. Selected in M3: logistic regression; the M4 rerun on v3 data selected an MLP. See [The recall model](#the-recall-model).
- **Experiments in Weights & Biases.** E1–E5 (model family, features, tuning sweeps, wrong forgetting assumptions, data size). Results: [`docs/examples/experiments.md`](docs/examples/experiments.md).
- **A session simulator** (`src/session-simulator`): simulated people built from the hidden ground truth (three forgetting rules, decline, day-to-day noise, a spacing effect, hint benefits). It is the only code that reads ground truth; the trainer's `simulate` and `policy` steps call it.
- **An evaluation framework** that scores one session (a report card) and scores overall (model quality; adaptive vs. fixed-hint vs. random policy on the same simulated people, with bootstrap CIs and a weighting sensitivity check). [`docs/evaluation_plan.md`](docs/evaluation_plan.md).
- **Adaptive sessions.** `recall-service` (`src/model-deploy`) serves the model; the API adds `GET /families/{id}/adaptive/next-cue`, `GET /families/{id}/recall-predictions` and `kind: "adaptive"` sessions, and falls back to the baseline if recall-service is down. The Session tab has a baseline/adaptive switch. [`docs/api.md`](docs/api.md).
- **The pre-registered adaptive policy lost**, and selection only became the default post hoc. See [Policy results](#policy-results).
- **Vertex AI.** A custom training job (`make train-vertex`) and a pipeline `simulate → featurize → train → evaluate → register` (`src/ml-workflow`, `make pipeline-run`), which promotes a model to the W&B `production` alias only if it passes the evaluation gate. The same steps run locally with no credentials (`make pipeline-local`).
- **Google Cloud deployment.** Four Cloud Run services, three Cloud Run jobs, Cloud SQL (Postgres 17 + pgvector), synthetic data mounted from GCS, secrets in Secret Manager. [`docs/deployment.md`](docs/deployment.md).
- **Monitoring.** Cloud-Logging-native JSON logs, request logs, four log-based metrics (errors, prediction latency, predicted-p distribution, fallbacks), a dashboard and a 5xx alert. [`docs/monitoring.md`](docs/monitoring.md).
- **Real data ingested with real models.** 10 participants, 50 memories with photo, description and voice (`data-v3`); aggregates in [`docs/examples/pilot_summary.md`](docs/examples/pilot_summary.md). Not deployed to the cloud.
- Results for the presentation on one page: [`docs/m3_results.md`](docs/m3_results.md).

### What Milestone 2 shipped

The memory graph and its RAG pipeline: the data-collector validates data and enforces consent; the data-processor transcribes voice notes, describes photos (scene only), extracts one event per upload, assigns provenance in code, resolves people, links duplicate events and flags conflicts, then embeds one chunk per memory into pgvector; the api-service retrieves within one family. The details moved to [`docs/architecture.md`](docs/architecture.md):

- [The RAG pipeline in eleven steps](docs/architecture.md#the-rag-pipeline-in-eleven-steps), with the `make demo` retrieval example.
- [Reproducible ingestion](docs/architecture.md#reproducible-ingestion): why `make repro-check` passes.
- [Schema overview](docs/architecture.md#schema-overview) of `db/init.sql`.
- [Design decisions (Milestone 2)](docs/architecture.md#design-decisions-milestone-2) and [credentials and security](docs/architecture.md#credentials-and-security).


#### Milestone 2 requirements and where to find them

| Requirement | Where |
|---|---|
| Python containers, each with uv `pyproject.toml` + `uv.lock` | `src/{data-collector,data-processor,api-service,synthetic-generator}/` (`Dockerfile`, `pyproject.toml`, `uv.lock`) |
| One-command pipeline | `make run` (`docker-compose.yml`) |
| Data versioning | DVC (`data/raw/real.dvc`, `data/cache/real.dvc`, `data/{synthetic,ground_truth,cache}/generated.dvc`; tag `data-v2.1`), [`docs/data_versioning.md`](docs/data_versioning.md) |
| RAG: collection → chunking → embedding → vector DB | collector → processor `steps/` → `memory_chunks` (pgvector) |
| Retrieval example, input → output | [`docs/examples/retrieval_example.json`](docs/examples/retrieval_example.json) |
| Sample input → output artifact | [`docs/examples/sample_ingestion/`](docs/examples/sample_ingestion/) |
| Pipeline logs | [`docs/examples/logs/`](docs/examples/logs/) (JSON lines from a full run); live logs in `logs/<service>.jsonl` |
| Mock-up + working app skeleton | [`docs/mockups/`](docs/mockups/), `src/frontend` ↔ `src/api-service` |
| Running instances | [`docs/screenshots/`](docs/screenshots/) |
| Tests + CI | `make test` (150 tests at M2, 88–97% line coverage per service; 257 tests across 9 services at the end of M3), `.github/workflows/ci.yml` |

#### Milestone 1 feedback addressed

- Broader framing: brain health across the cognitive spectrum, with healthy users as the baseline and first real data. Dementia remains the motivation.
- Explicit evaluation, with targets and dataset sizes: [`docs/evaluation_plan.md`](docs/evaluation_plan.md).
- TF guidance:
  - photos and voice only (no video);
  - voice features from word timestamps;
  - a high / medium / low resonance rating recorded on every baseline attempt;
  - 9 distinct synthetic voices in the seed set;
  - model names and owners in the diagram, and pre- vs post-processing explained in [`docs/architecture.md`](docs/architecture.md#pre-processing-processing-post-processing).

### Limits at the end of Milestone 3

**Limits now.**

- The recall model is trained and evaluated on simulated people only. Its test AUC (0.633) is below the simulator's own ceiling (0.725).
- The adaptive default (selection only) was chosen post hoc, and its gain is not distinguishable from zero for power-law families or healthy-baseline people.
- The pilot has no recall attempts yet, so nothing real checks the simulator.
- The app has no login yet; that is why the cloud holds only synthetic data and uploads are off.

**Next steps (Milestones 4 and 5).**

- Milestone 4 (frontend): remote collection through the deployed app (participants upload their own photos and voice notes, with the same consent questions and metadata stripping on the server); a family verification flow for unverified facts and duplicate candidates; the adaptive session as the main screen.
- The pilot follow-up session ([`docs/collection/followup_session.md`](docs/collection/followup_session.md)): the first real recall attempts, as a check on the simulator and the model.
- Confirm the post-hoc default (selection only, start at the open prompt) on fresh simulated people and on the pilot follow-up sessions, and decide whether a score that also rewards fewer failed attempts should bring back hint starts ([`docs/m3_results.md`](docs/m3_results.md)).
- Model migration (done in M4, see [`docs/decisions_m4.md`](docs/decisions_m4.md)): `gpt-5-mini-2025-08-07` shuts down on December 11, 2026. Move the processor's photo description and extraction (`VLM_MODEL`, `EXTRACTION_MODEL`) to a supported model, then re-warm the recorded-response cache (`make warm-cache`).
- Privacy: local `faster-whisper` so real voice notes never leave our infrastructure.
- Linking in three bands (M4): auto-link when certain, ask the family in the middle band, keep separate below it.
- Milestone 5: drift monitoring against the training distribution, Kubernetes with manual scaling, CI/CD on merge to `main`, and retraining gated on the same evaluation rule.
