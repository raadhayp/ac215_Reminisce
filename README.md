# Reminisce

Reminisce is a memory companion for brain health. Family members upload photos and voice notes about shared memories, and Reminisce turns them into a family-verified memory graph: who was there, where, when, and what happened. What relatives said is kept strictly apart from what models guess. Milestone 3 adds an adaptive recall session: a learned recall model picks which memory to cue next.

Healthy people are our baseline and first real data. Early cognitive decline, including young-onset Alzheimer's, is the motivation. Reminisce is not a medical device and makes no diagnosis.

Harvard AC215 (Productionizing AI) · Milestone 3 · LLM track (RAG pipeline) · Raadhay Patel & Zani Xu

---

## What's new in Milestone 3

Everything in this section was added since Milestone 2. Part 1 of the milestone (the M2
feedback fixes) is listed further down under [Changes since Milestone 2](#changes-since-milestone-2).

- **NEW: a recall model.** Predicts how likely a person is to recall a memory unaided right now.
  Six model families (constant, per-memory rate, logistic regression, LightGBM, MLP, half-life
  regression written out in numpy), one feature function shared by training and serving
  (`reminisce_common/features.py`), split by family. Selected: **logistic regression**, by a rule
  written down before the experiments ran ([`docs/model_selection.md`](docs/model_selection.md)).
- **NEW: experiments in Weights & Biases.** E1–E5 (model family, features, tuning sweeps, wrong
  forgetting assumptions, data size): 73 runs (41 of them the E3 sweeps), plus the final test
  run, in [`raadhaypatel-work/reminisce-recall`](https://forge.coreweave.com/wandb/raadhaypatel-work/reminisce-recall).
  Results: [`docs/examples/experiments.md`](docs/examples/experiments.md).
- **NEW: a session simulator** (`src/session-simulator`): simulated people built from the hidden
  ground truth (three forgetting rules, decline, day-to-day noise, a spacing effect, hint
  benefits). It is the only code that reads ground truth; the trainer's `simulate` and `policy`
  steps call it.
- **NEW: an evaluation framework** that scores one session (a report card) and scores overall
  (model quality; adaptive vs. fixed-hint vs. random policy on the same simulated people, with
  bootstrap CIs and a weighting sensitivity check). [`docs/evaluation_plan.md`](docs/evaluation_plan.md).
- **NEW: adaptive sessions.** `recall-service` (`src/model-deploy`) serves the model;
  the API adds `GET /families/{id}/adaptive/next-cue`, `GET /families/{id}/recall-predictions`
  and `kind: "adaptive"` sessions, and falls back to the baseline if recall-service is down.
  The Session tab has a baseline/adaptive switch. [`docs/api.md`](docs/api.md).
- **Result: the pre-registered adaptive policy lost.** Starting the hint ladder from the
  predicted p scored −0.291 [−0.300, −0.282] against the fixed-hint baseline. We traced it to a
  conflict between the hint-start rule and the credit-based score (a cue that starts at a hint
  cannot earn full credit). Selection only (the model picks the memory, every cue starts at the
  open prompt) wins overall, +0.012 [+0.008, +0.015], and is now the default
  (`ADAPTIVE_START_LEVELS=zero`). Its gain is not in every group: for power-law families and
  healthy-baseline people the CI includes 0. This switch is a post-hoc decision. The hint-start variant stays available
  (`ADAPTIVE_START_LEVELS=spec`) because it cuts failed attempts per cue from 0.82 to 0.14.
- **NEW: Vertex AI.** A custom training job (`make train-vertex`) and a pipeline
  `simulate → featurize → train → evaluate → register` (`src/ml-workflow`, `make pipeline-run`),
  which promotes a model to the W&B `production` alias only if it passes the evaluation gate.
  The same steps run locally with no credentials (`make pipeline-local`).
- **NEW: Google Cloud deployment.** Four Cloud Run services, three Cloud Run jobs, Cloud SQL
  (Postgres 17 + pgvector), synthetic data mounted from GCS, secrets in Secret Manager.
  [`docs/deployment.md`](docs/deployment.md).
- **NEW: monitoring.** Cloud-Logging-native JSON logs, request logs, four log-based metrics
  (errors, prediction latency, predicted-p distribution, fallbacks), a dashboard and a 5xx alert.
  [`docs/monitoring.md`](docs/monitoring.md).
- **NEW: real data.** 10 participants, 50 memories with photo, description and voice
  (`data-v3`), ingested with real models; aggregates in
  [`docs/examples/pilot_summary.md`](docs/examples/pilot_summary.md). Not deployed to the cloud.
- Results for the presentation on one page: [`docs/m3_results.md`](docs/m3_results.md).

### Milestone 3 requirements and where to find them

| Requirement | Where |
|---|---|
| Experiment tracking with W&B | W&B project above; every run logs config, data version, git commit, metrics, calibration plot, feature weights and the model artifact (`src/model-training/trainer/tracking.py`) |
| Serverless training on Vertex AI, reproducible | `make train-vertex`, job config [`src/model-training/vertex/job.yaml`](src/model-training/vertex/job.yaml); multi-GPU is not applicable (a linear model on ~23k training rows trains in seconds on one CPU) |
| Model registry | W&B Model Registry: artifact `recall-logistic` with `candidate` / `production` aliases; `GET /model` on recall-service reports the registered version |
| Model and API on Cloud Run | `make deploy`; URLs below; [`docs/deployment.md`](docs/deployment.md) |
| Vertex AI Pipeline (preprocess, train, evaluate) | [`src/ml-workflow/`](src/ml-workflow/), `make pipeline-run`, compiled `src/ml-workflow/pipeline.yaml` |
| Monitoring | `make gcp-monitoring`, [`docs/monitoring.md`](docs/monitoring.md) |
| API exposing predictions, documented and tested | [`docs/api.md`](docs/api.md); tests in `src/model-deploy/tests` and `src/api-service/tests`; OpenAPI at `/docs` |
| Evidence screenshots | [`docs/screenshots/README.md`](docs/screenshots/README.md) lists each one with the command that produces it (M3 screenshots: to be added) |

### Deployed services

| Service | URL |
|---|---|
| App (frontend) | https://frontend-xrfclq4icq-ue.a.run.app |
| API (OpenAPI docs at `/docs`) | https://api-service-xrfclq4icq-ue.a.run.app |
| recall-service | https://recall-service-xrfclq4icq-ue.a.run.app |

Public for the teaching staff; only synthetic data is in the cloud. Uploads are switched off
there (`PUBLIC_DEMO=true`). The database is paused between grading sessions with
`make cloud-pause`; if a page loads but shows no families, it is paused.

### How to reproduce training

1. **W&B setup** (optional; without a key everything runs with `WANDB_MODE=offline`): in `.env`
   set `WANDB_API_KEY`, `WANDB_ENTITY` and `WANDB_BASE_URL` (our W&B runs on CoreWeave:
   `https://api.forge.coreweave.com`).
2. **Simulate sessions** from the ground truth: `make simulate` (writes
   `data/simulated/current/`, data version `sim-…`).
3. **Train one model**: `make train` (the selected config, `src/model-training/configs/recall.yaml`)
   or `make train MODEL=hlr`. The run appears in W&B with the model as an artifact.
4. **All experiments**: `make experiments` (E1–E5, selection, the single test evaluation, the
   policy comparison), then `make experiments-report`.
5. **On Vertex AI**: `make train-iam` once, then `make train-vertex`. It builds and pushes the
   training image, uploads the simulated dataset, and creates a CPU custom job from
   `src/model-training/vertex/job.yaml`. The W&B key comes from Secret Manager. Follow it in the
   Console (Vertex AI → Training → Custom jobs) or with
   `gcloud ai custom-jobs list --region us-east1`.

### How to run the pipeline

```bash
make pipeline-local     # simulate → featurize → train → evaluate → register, locally, W&B offline
make pipeline-compile   # rewrite src/ml-workflow/pipeline.yaml (CI checks it compiles)
make pipeline-run       # submit to Vertex AI Pipelines (root gs://$GCS_BUCKET/pipeline-root)
```

The register step promotes to `production` only if the model beats the per-memory baseline on
validation AUC and its ECE is within 0.05; otherwise it registers `candidate` and says why.

### How to deploy and redeploy

```bash
make gcp-bootstrap && make gcp-db   # once: APIs, service accounts, secrets, Cloud SQL + schema
make deploy                         # build, push, upload data, jobs, ingest, services
make deploy STEP=services           # redeploy only the services (e.g. after a new production model)
make gcp-monitoring                 # metrics, dashboard, alert
make smoke-cloud                    # curl every deployed service
make cloud-pause / make cloud-resume
```

### How to call the API

```bash
API=https://api-service-xrfclq4icq-ue.a.run.app            # or http://localhost:8000 locally
RECALL=https://recall-service-xrfclq4icq-ue.a.run.app      # or http://localhost:8200 locally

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
```

The Milestone 3 endpoints, with request and response examples: [`docs/api.md`](docs/api.md). Every endpoint is in the OpenAPI docs at `/docs` on each service.

### Logs and dashboards

- Logs: Cloud Console → Logging → Logs Explorer; ready-made queries in
  [`docs/monitoring.md`](docs/monitoring.md). Locally: `make logs` and `logs/<service>.jsonl`.
- Dashboard: Cloud Console → Monitoring → Dashboards → "Reminisce (M3)".
- Experiments: the W&B project above.

---

## Quick start (no API key needed)

Prerequisites: Docker Desktop (running), `make`, `git`, and [uv](https://docs.astral.sh/uv/).

```bash
make setup     # creates .env from .env.example (mock mode) and checks your tools
make run       # builds and starts all services; the first build takes a few minutes
open http://localhost:3000
```

`make run` is the whole pipeline in one command. It ingests the 3 seed families (24 memories, 25 photos, 12 voice notes), builds the memory graph and embeddings, then serves the app. Mock mode replays real model outputs recorded in `data/cache/synthetic/`, so you see actual Whisper and gpt-5-mini results without a key.

| Command | What it does |
|---|---|
| `make test` | pytest for every Python service (models mocked, Postgres in Docker) |
| `make lint` | ruff (Python) and ESLint (frontend) |
| `make demo` | one retrieval per family, saved to `docs/examples/retrieval_example.json` |
| `make export-sample` | one processed photo + voice note, saved to `docs/examples/sample_ingestion/` |
| `make synth CONFIG=configs/synthetic/ci.yaml` | generate a dataset (mock mode: no key, a few seconds); `v2.yaml` for 30 families |
| `make synth-validate` / `make synth-push` | re-check a generated dataset / `dvc add` + `dvc push` it |
| `SYNTHETIC_SETS=seed,generated make run` | run the app on the seed families plus every generated dataset on disk |
| `make e2e-generated` | generate the ci dataset, ingest it with the real containers, check the API serves it |
| `make repro-check` | ingest the seed set twice from scratch (separate database on port 5434); fail on any drift |
| `make calibrate DATASET=v2` | event-match threshold precision/recall on a generated dataset's labeled pairs |
| `make intake ARGS="status"` | real-memory intake CLI (see [`docs/real_data_protocol.md`](docs/real_data_protocol.md)) |
| `make data-pull` / `make data-push` | DVC pull / push every tracked dataset (needs GCS credentials) |
| `make logs` / `make down` / `make clean` | follow logs / stop / stop and delete the database |

### With a real OpenAI key

```bash
# in .env: MOCK_MODELS=false and OPENAI_API_KEY=sk-...
make clean && make run     # every model call is real and recorded to data/cache/
make warm-cache            # or: re-ingest once with real models, then return to mock mode
make synthetic-media       # missing photos and voices for the seed families; skips existing files
```

### Environment and containers

Each service runs in its own container. The Python services (including the synthetic-generator) each have their own `Dockerfile`, `pyproject.toml` and committed `uv.lock` (the frontend pins its packages with `package-lock.json`), so dependencies are pinned per service and builds are reproducible on any machine. The Python Dockerfiles share one pattern: Python 3.12 slim base, the `uv` binary copied from a pinned image, `uv sync --frozen --no-dev`, and a non-root user.

```bash
docker compose build                    # build every image
docker compose build data-processor     # build one image
docker compose up -d postgres           # just the database
docker compose up api-service           # the API plus the services it depends on
cd src/api-service && uv sync           # local virtual environment for one service
```

---

## Changes since Milestone 2

- **Synthetic data generator** (`src/synthetic-generator`, `make synth`): config-driven, seeded generation of families with photos, voice notes, labeled hard cases and hidden ground truth; 11 automatic quality checks with retries; a report per dataset. Details: [`docs/synthetic_data.md`](docs/synthetic_data.md).
- **Generated data lives in DVC, not git.** New layout under `data/{synthetic,ground_truth,cache}/generated/`; only the 3 hand-built seed families stay in git, as test fixtures. `SYNTHETIC_SETS=seed,generated` loads generated data; the default run is unchanged.
- **New data version ID**: `syn-<seed>+gen-<generated|none>+real-<real|none>`. See [`docs/data_versioning.md`](docs/data_versioning.md).
- **Real-memory intake CLI** (`make intake`): consent per item, HEIC to JPEG, EXIF/GPS stripping, duplicate checks, name-free status, one-command DVC publish. Participant kit and Ed recruiting post in [`docs/collection/`](docs/collection/).
- **Real pilot: 10 people, 50 memories (`data-v3`).** Each participant gave 5 photos, a written description of each and one recording talking through all five, cut into per-memory clips. All 50 went through the intake CLI and were ingested with real models (100 of 100 media items, 0 failures); the responses are recorded in `data/cache/real` so the pilot replays in mock mode. Aggregates only (no content) in [`docs/examples/pilot_summary.md`](docs/examples/pilot_summary.md); how this batch differs from the standard protocol in [`docs/real_data_protocol.md`](docs/real_data_protocol.md#the-november-2026-pilot-batch-data-v3); the planned follow-up session that turns it into recall data in [`docs/collection/followup_session.md`](docs/collection/followup_session.md). Real data stays out of the cloud deployment.
- **Shared validator**: the file formats, consistency checks and life-period rule moved into `reminisce_common`, so the collector and the generator validate data the same way.
- **Schema**: `media_items.source` allows `generated`, and generated data has its own model-response cache (`data/cache/generated/`). Run `make clean` once to recreate the database.
- **CI**: the generator is in the test matrix, and a new job generates a small dataset and ingests it end to end with the real containers.
- **Reproducibility check** (`make repro-check`): ingests the seed set twice from scratch and fails if any chunk or embedding drifts. See [Reproducible ingestion](#reproducible-ingestion).
- **Threshold calibration** (`make calibrate`): precision and recall of the event-match threshold on labeled same-event and near-miss pairs, in [`docs/examples/threshold_calibration.md`](docs/examples/threshold_calibration.md). Similarity alone cannot separate them (same-event 0.864–0.974, near-miss 0.897–0.962), so the threshold stays at 0.94 and dates do the separating.
- **Stricter date rule for linking**: two dates that are both a year or finer must be within 1 year (was 2); decades keep 2. Near-miss false merges on the v2 (real-model run) pairs drop from 3/9 to 1/9, with 6/9 duplicates still linked; the 1992/1993 citizenship conflict still links and is flagged.
- **Same photo, two relatives**: the same file uploaded by another family member is now kept as their own account (it used to be dropped), and a perceptual hash links the same photo when dates are compatible.
- **Duplicate candidates**: unlinked pairs at or above 0.92 that share a person, or the same photo with distant dates, are logged to `duplicate_candidates`; families can review them through `GET`/`POST /families/{id}/duplicate-candidates`. Nothing acts on decisions yet; they are labeled data for M4.

---

## Milestone 2 feedback addressed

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

---

## Architecture

```mermaid
flowchart LR
    subgraph data["Data (versioned)"]
        SYN["data/synthetic/families<br/>seed set, git"]
        GEN["data/synthetic/generated<br/>DVC → GCS"]
        REAL["data/raw/real<br/>DVC → GCS"]
        CACHE["data/cache<br/>recorded model outputs"]
    end
    subgraph offline["Data creation (Raadhay)"]
        SG["synthetic-generator<br/>plan · write · media · truth · validate"]
        IN["intake CLI<br/>consent · EXIF strip · publish"]
    end
    SG --> GEN
    IN --> REAL
    subgraph pipeline["Ingestion pipeline (Raadhay)"]
        COL["data-collector<br/>one-shot job<br/>validate · consent · register"]
        PROC["data-processor :8100"]
    end
    subgraph models["Models (behind models.py)"]
        W["OpenAI whisper-1<br/>transcript + word timestamps"]
        V["OpenAI gpt-5-mini-2025-08-07<br/>scene description"]
        X["OpenAI gpt-5-mini-2025-08-07<br/>event extraction"]
        E["BAAI/bge-small-en-v1.5<br/>fastembed, local, 384-d"]
    end
    PG[("PostgreSQL 17 + pgvector<br/>memory graph + embeddings")]
    subgraph app["App (Zani)"]
        API["api-service :8000<br/>FastAPI · retrieval · uploads"]
        FE["frontend :3000<br/>React + nginx"]
    end

    SYN --> COL
    REAL --> COL
    COL -->|pending uploads + data version| PG
    PG --> PROC
    PROC --> W & V & X & E
    CACHE <-->|mock replay / record| PROC
    PROC -->|events · facts · people · chunks| PG
    FE -->|/api| API
    API -->|family-scoped SQL + vector search| PG
    API -->|query embedding| E
    API -->|new upload| PROC

    subgraph ml["Recall model (Milestone 3)"]
        GT["data/ground_truth<br/>hidden, DVC"]
        SIM["session-simulator<br/>simulated sessions"]
        TR["model-training<br/>trainer · experiments · evaluate"]
        WB["W&B<br/>runs + Model Registry"]
        VX["Vertex AI<br/>custom job + pipeline"]
        RS["recall-service :8200<br/>/predict · /model"]
    end
    GT --> SIM --> TR
    TR --> WB
    VX -->|runs| TR
    TR -->|production model| RS
    API -->|features → p| RS
```

In the cloud the same containers run on Cloud Run (services: `frontend`, `api-service`,
`recall-service`, `data-processor`; jobs: `data-collector`, `data-processor-batch`, `db-init`),
with Cloud SQL for Postgres and the synthetic data mounted from GCS. See
[`docs/deployment.md`](docs/deployment.md).

### Ownership

| Area | Owner | Covers |
|---|---|---|
| Data and ingestion | Raadhay | synthetic and real data, data-collector, data-processor, models, provenance rules, entity resolution, conflict detection, DVC, GCP |
| App and serving | Zani | api-service, retrieval, frontend, Docker Compose, tests, CI |

### Services

| Service | Port | Type | Responsibility |
|---|---|---|---|
| `postgres` | 5433 (127.0.0.1 only) | infra | PostgreSQL 17 + pgvector; schema from `db/init.sql` |
| `data-collector` | — | one-shot job | load and validate data, enforce consent, register uploads as `pending`, record the data version |
| `data-processor` | 8100 (127.0.0.1 only) | service | process all pending uploads on startup, then `POST /process/{id}` for new ones |
| `api-service` | 8000 (127.0.0.1 only) | service | REST API for the app; OpenAPI docs at http://localhost:8000/docs |
| `frontend` | 3000 (127.0.0.1 only) | service | React app served by nginx; `/api/*` is proxied to api-service |
| `synthetic-generator` | — | CLI (compose profile `generate`, not in `make run`) | generate, validate and label synthetic datasets; usually run on the host with `make synth` |
| `recall-service` | 8200 (127.0.0.1 only) | service (new in M3) | serves the recall model: `/health`, `/model`, `/predict` |
| `session-simulator` | — | CLI (new in M3) | simulated sessions from hidden ground truth (`make simulate`, `make simulate-to-db`) |
| `model-training` | — | CLI + image (new in M3) | trainer, experiments, evaluation; the Vertex AI job and pipeline steps run this image |
| `ml-workflow` | — | CLI (new in M3) | compiles and submits the Vertex AI pipeline |

Cloud Run names: `frontend`, `api-service`, `recall-service`, `data-processor` (services) and
`data-collector`, `data-processor-batch`, `db-init` (jobs), all listening on 8080 in the cloud.

Compose health checks enforce the startup order: postgres healthy → collector exits 0 → processor healthy (after its batch) → api healthy → frontend.

### Repository layout

```
db/init.sql                  schema (the memory graph)
src/common/                  shared package: config, db, logging, embeddings, schemas, storage
src/data-collector/          one-shot ingestion job, plus intake.py (real-memory intake CLI)
src/synthetic-generator/     synthetic dataset generator (CLI)
configs/synthetic/           generator configs: v2.yaml (30 families), ci.yaml (2 families)
src/data-processor/          models.py + steps/{transcribe,describe,extract,resolve,link,photo_hash,chunk}.py
src/api-service/             FastAPI app
src/frontend/                React + Vite + nginx
src/session-simulator/       simulated sessions from ground truth (M3)
src/model-training/          recall model trainer, experiments, evaluation, Vertex job (M3)
src/model-deploy/            recall-service (M3)
src/ml-workflow/             Vertex AI pipeline (M3)
src/deployment/              GCP scripts: bootstrap, Cloud SQL, Cloud Run deploy, monitoring (M3)
models/release/recall/       a small committed copy of the selected model (served locally)
data/                        seed set, ground truth, caches, real_template (generated + real data via DVC)
scripts/                     retrieval demo, sample export, repro check, threshold calibration,
                             duplicate-candidate report, CI helpers (generated-ingest check, batch wait)
docs/                        architecture, data versioning, synthetic data, collection kit, evidence
```

---

## The pipeline (RAG)

What happens to one upload, from photo to searchable memory. The full walkthrough is in [`docs/architecture.md`](docs/architecture.md).

**Pre-processing (data-collector)**
1. Validate each family's data: the uploader is a family member, dates are well formed and fall inside the lifetimes of the people mentioned, ages are plausible, narratives are non-empty, files exist.
2. Reject real uploads without consent.
3. Hash each file (re-running never duplicates an upload) and store the family's notes exactly as written.

**Processing (data-processor)**

4. Voice note: Whisper transcribes it with word timestamps; we compute speech rate and pauses.
5. Photo: gpt-5-mini describes the scene only. The schema has no fields for names, relationships or dates.
6. Extraction: gpt-5-mini merges notes, transcript and scene into one memory event, claiming a source for each field.

**Post-processing (data-processor)**

7. Provenance: code, not the model, decides what is verified. A value is verified only if the family's own notes support it. Everything else is stored as unverified.
8. Entity resolution: match people within the family by normalized name, aliases, nicknames and relationship. Unknown people are flagged for family confirmation.
9. Linking and conflicts: if the upload describes an existing memory, link it. If a detail disagrees with a verified fact, keep both and flag the conflict. Nothing is auto-resolved.
10. Chunking and embedding: one memory = one chunk, built from a fixed template, embedded locally, and stored in pgvector.

**Retrieval (api-service)**

11. A question is embedded with the same model, compared by cosine similarity against that family's chunks only, and the top matches are returned with their scores and exact chunk text.

Example from `make demo`, Okafor family, query "when did Grace become an American citizen?":

| Rank | Memory | Score |
|---|---|---|
| 1 | Mom becomes a citizen | 0.697 |
| 2 | Grace's nursing graduation | 0.579 |
| 3 | Night shifts at Ben Taub | 0.564 |

Full input → output for every family: [`docs/examples/retrieval_example.json`](docs/examples/retrieval_example.json).

### Reproducible ingestion

`make repro-check` ingests the seed set twice, each time into an empty database, with the real containers in mock mode. For all 24 memories, the chunk text is byte-identical and the embedding cosine is 1.000000 (the bar is 0.9999), and the text matches the committed baseline in [`docs/examples/repro/chunk_hashes.json`](docs/examples/repro/chunk_hashes.json). It holds because:

- **The chunk template is deterministic.** `steps/chunk.py` sorts facts, people and scenes, so input order never changes the text. Its version (`CHUNK_STRATEGY_VERSION`, now `event-v2`) is stored with every chunk; changing the template means bumping it and refreshing the baseline (`make repro-check ARGS=--update-baseline`).
- **The embedding model is pinned and runs locally.** `BAAI/bge-small-en-v1.5` on ONNX via fastembed is baked into the image at build time, with no network call and no provider-side model update.
- **Model responses are cached by content hash.** Transcripts, scene descriptions and extractions are keyed by sha256 of the input plus the model ID, so re-ingesting replays the same outputs instead of sampling new ones.
- **Processing order is fixed.** Items are processed in registration order, and linking takes a per-family lock.

One known source of change: the "recent" life period is relative to today, so a memory can move from "recent" to "midlife" when a year passes, which changes its chunk. The check would flag it, and the fix is a baseline refresh.

---

## Schema overview

`db/init.sql`: plain relational tables form the graph. Every table with family data has a `family_id` and an index on it.

- Graph: `families`, `people` (aliases, `needs_confirmation`), `memory_events`, `event_people`, `event_media`, `media_items` (family notes stored verbatim)
- Provenance: `facts(field, value, source, verified, conflict_group)`. Only `family_upload` facts may be verified; a CHECK constraint enforces it.
- Model outputs: `transcripts` (raw Whisper JSON + voice features), `scene_descriptions`
- Retrieval: `memory_chunks(event_id, embedding vector(384))` with an HNSW cosine index
- Sessions (training data for the recall model): `sessions`, `recall_attempts(hint_level, outcome, resonance)`
- Lineage: `pipeline_runs(data_version, git_commit, models, counts)`

---

## Data and versioning

| | Families | Memories | Photos | Voice notes | Stored in |
|---|---|---|---|---|---|
| Synthetic seed set | 3 | 24 | 25 | 12 | git (test fixtures) |
| Synthetic generated, `v2` | 30 | 251 | 260 | 84 | DVC → private GCS bucket |
| Real (team pilot) | 2 | 11 | 11 | 0 | DVC → private GCS bucket |
| Real (pilot batch, `data-v3`) | 10 | 50 | 50 | 50 | DVC → private GCS bucket |

Each seed family has a focal person (healthy baseline, mild decline, moderate decline) and 3–4 relatives. The seed data includes two hard cases on purpose: two relatives in `fam-okafor` upload the same citizenship ceremony as 1992 and 1993 (conflict detection), and in `fam-russo` the same person appears as "Grandpa Joe" and "Joseph Russo" (entity resolution).

Generated datasets add diversity and labeled hard cases at scale: same-event pairs (some with a conflicting year or place), aliases, near-miss pairs (different memories with the same people and place) and sparse items, plus single-uploader and friends-only families. The `v2` numbers above are from its real-model run (gpt-5-mini text, gpt-image-2 photos, gpt-4o-mini-tts voices; about $14.43); how generation and validation work is in [`docs/synthetic_data.md`](docs/synthetic_data.md).

The team pilot follows [`docs/real_data_protocol.md`](docs/real_data_protocol.md): each of us told the story behind our own photos, and the other uploaded them as the "family member." Both of us consented. Photos were converted to JPEG with all metadata stripped.

Hidden ground truth (`data/ground_truth/`, and `data/ground_truth/generated/` for generated data) holds each simulated person's memory strength and forgetting rule, for evaluating the recall model. No ingestion or app container mounts it and no service reads it; only the session simulator does (also when the trainer's `simulate` and `policy` steps call it), so the system cannot learn its own simulator's assumptions. The simulator supports three rules (exponential, power law, retrograde gradient); two seed families and most generated ones forget by rules the recall model does not assume.

### Which data version each container uses

The data version ID is `syn-<hash of the seed set>+gen-<hash of generated data or none>+real-<DVC md5 or none>`. The collector computes it at the start of every run and writes it to `pipeline_runs`. The app footer shows it.

| Container | Reads | Data version |
|---|---|---|
| data-collector | `data/synthetic/` (seed, and generated if `SYNTHETIC_SETS` includes it) and `data/raw/real/` from the mounted volume | computes the ID and writes a `pipeline_runs` row |
| data-processor | uploads registered by the collector, their media files, and `data/cache/` | stamps the events, facts and chunks it writes with that run's `pipeline_run_id` |
| api-service | the database, plus media files to serve them | serves `/runs/latest` so the UI shows the version |

Any memory can be traced back to the data version and model versions that produced it. Reproducing a version and the DVC commands are in [`docs/data_versioning.md`](docs/data_versioning.md).

---

## Models

All model IDs come from environment variables and are recorded on every pipeline run (`pipeline_runs.models`, shown in the app footer).

| Step | Model (pinned) | Settings | Why |
|---|---|---|---|
| Transcription | OpenAI `whisper-1` | `verbose_json`, word + segment timestamps, filler-word prompt | Word timestamps give us pauses and speech rate; the prompt keeps "um" and "uh" |
| Photo description | OpenAI `gpt-5-mini-2025-08-07` | minimal reasoning, `detail="high"`, Structured Outputs | Cheap vision model; the strict schema allows scene fields only |
| Event extraction | OpenAI `gpt-5-mini-2025-08-07` | low reasoning, Structured Outputs | Reliable JSON with a claimed source per field |
| Embeddings | `BAAI/bge-small-en-v1.5` via fastembed | 384-d, cosine, local ONNX | Strong small retrieval model; runs on CPU with no torch, network or cost |
| Synthetic family text | OpenAI `gpt-5-mini-2025-08-07` (`GENERATOR_MODEL`) | low reasoning, Structured Outputs, prose only | Code fixes every fact; runs once per dataset, cached by content hash and versioned in DVC |
| Synthetic photos | OpenAI `gpt-image-2-2026-04-21` (seed set: `gpt-image-1`, now retired) | 1024², medium quality | Seed photos were generated once and committed; generated datasets go to DVC |
| Synthetic voices | OpenAI `gpt-4o-mini-tts-2025-12-15` | one distinct voice per speaker, scripts with fillers and pauses | Seed voices committed; generated ones go to DVC |
| Recall model (M3) | logistic regression (scikit-learn), C = 0.001 | 17 features from `reminisce_common/features.py`, trained on simulated sessions | Selected by a pre-stated rule over six model families; calibrated (test ECE 0.041) and simple. See [`docs/model_selection.md`](docs/model_selection.md) |

---

## Design decisions

| Decision | Why |
|---|---|
| pgvector instead of ChromaDB (the course template uses ChromaDB) | One stateful service instead of two, which halves setup and backups now and Kubernetes work in M5. Cloud SQL supports pgvector, so the same schema runs managed in M3. Facts and embeddings live together, so one `family_id` filter isolates every query, including vector search. |
| Postgres tables as the graph | People, events, media and facts are simple joins; no graph database to learn or run. |
| One memory = one chunk | A memory is what someone actually asks about. Token-window chunks would split a memory and blend neighbours. |
| Verified facts only from families | Model outputs never overwrite family facts. Code decides provenance. Conflicts are flagged, never resolved. |
| Scene-only vision output | A model must never decide who is in a family photo. |
| Word timestamps for voice | Pauses, hesitations and speech rate carry signal that text does not. Descriptive only. |
| Mock mode | Graders without a key see the full system, and tests never call an API. |
| nginx `/api` proxy | No backend address is baked into the frontend, so the same build works locally, on Cloud Run and on Kubernetes. |
| Env-var configuration | No hosts, ports, buckets or model names in code, so the same images run anywhere. |
| Per-family consent for model APIs | `allow_external_models` comes from each family's manifest and defaults to false. The processor calls OpenAI only for families that opted in; others are processed from their notes alone. In the team pilot only Zani's photos were sent to OpenAI; all 10 pilot-batch participants opted in. |
| Family isolation in code | DB helpers reject family-scoped SQL without a `family_id` parameter, API routes 404 on another family's resources, and tests check that retrieval never crosses families. |
| Event-match threshold 0.94, measured; dates within 1 year | Our templated chunks make unrelated memories in one family score up to 0.92, so the planned 0.85 would have merged separate events. On labeled pairs, similarity cannot separate duplicates from near-misses, and a false merge (two memories' facts mixed) is worse than a missed link, so 0.94 stays and the date rule does the separating. Borderline pairs are logged for families to decide. Details in `docs/architecture.md`. |

---

## Credentials and secrets

- Nothing secret is committed. `.env` is gitignored; `.env.example` holds only defaults.
- OpenAI key: only needed with `MOCK_MODELS=false`. It reaches containers as an environment variable from `.env` or your shell and is never baked into an image.
- GCP: the service-account key lives outside the repo (e.g. `~/.config/reminisce/gcp-key.json`). DVC on the host reads it through `GOOGLE_APPLICATION_CREDENTIALS`. The service account can only access our one bucket.
- Containers get no key in the default local run. With `docker-compose.gcp.yml`, the key is mounted read-only at `/secrets/gcp-key.json` and `STORAGE_BACKEND=gcs` sends uploads to the bucket.
- Cloud Run and Vertex AI: no key file at all. Each service, job and pipeline runs as its own service account (`reminisce-run`, `reminisce-train`) with least privilege (`reminisce-run` can read only `runtime/` and `models/` in the bucket), and secrets (`db-password`, `wandb-api-key`) come from Secret Manager. The cloud runs in mock mode and holds no OpenAI key.

### Security

- Every host port (app 3000, API 8000, Postgres 5433, processor 8100) is published on `127.0.0.1` only. The app has no login yet, and the API would otherwise let anyone on the same network read every family's memories. To demo from another device, use an SSH tunnel rather than opening the ports.
- Uploads must be JPG, PNG or WebP photos (≤ 15 MB) or MP3, M4A, WAV, WebM or OGG voice notes (≤ 25 MB), checked by extension and content type. Photo bytes must also decode as JPEG, PNG or WebP (no other Pillow decoder ever runs on family photos), and they are re-encoded from pixels only, so EXIF data such as GPS is never stored. Files are stored as `<family>/<sha256>.<ext>`, never under the uploaded file name.
- Media is only read from the data folders (`UPLOAD_DIR`, `SYNTHETIC_DIR`, `GENERATED_DIR`, `REAL_DIR`) or our own bucket; any other stored path returns 404. The upload status endpoint reports "processing failed" without the processor's error text, which stays in the logs.
- nginx hides its version and sends `X-Content-Type-Options`, `X-Frame-Options` and `Referrer-Policy` headers.
- Dependency audit (`pip-audit` on every `uv.lock`, `npm audit` on the frontend): the Python locks have no known vulnerabilities. `npm audit` reports 4 moderate issues, all in the ESLint toolchain (a ReDoS in `minimatch`). We leave them: ESLint runs only on our own source at build time and never ships in the nginx image, which serves static files, and the only fix npm offers is a major-version downgrade of ESLint.
- Containers run as non-root: the Python services as uid 1000, nginx from the unprivileged image, and Postgres as its own `postgres` user.

---

## Next steps (Milestones 4 and 5)

- Milestone 4 (frontend): remote collection through the deployed app (participants upload their own photos and voice notes, with the same consent questions and metadata stripping on the server); a family verification flow for unverified facts and duplicate candidates; the adaptive session as the main screen.
- The pilot follow-up session ([`docs/collection/followup_session.md`](docs/collection/followup_session.md)): the first real recall attempts, as a check on the simulator and the model.
- Confirm the post-hoc default (selection only, start at the open prompt) on fresh simulated people and on the pilot follow-up sessions, and decide whether a score that also rewards fewer failed attempts should bring back hint starts ([`docs/m3_results.md`](docs/m3_results.md)).
- Model migration (M4): `gpt-5-mini-2025-08-07` shuts down on December 11, 2026. Move the processor's photo description and extraction (`VLM_MODEL`, `EXTRACTION_MODEL`) to a supported model, then re-warm the recorded-response cache (`make warm-cache`).
- Privacy: local `faster-whisper` so real voice notes never leave our infrastructure.
- Linking in three bands (M4): auto-link when certain, ask the family in the middle band, keep separate below it.
- Milestone 5: drift monitoring against the training distribution, Kubernetes with manual scaling, CI/CD on merge to `main`, and retraining gated on the same evaluation rule.

---

## Appendix: Milestone 2 requirements and where to find them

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
| Tests + CI | `make test` (150 tests at M2, 88–97% line coverage per service; 255 tests across 9 services in M3), `.github/workflows/ci.yml` |

---

## Appendix: Milestone 1 feedback addressed

- Broader framing: brain health across the cognitive spectrum, with healthy users as the baseline and first real data. Dementia remains the motivation.
- Explicit evaluation, with targets and dataset sizes: [`docs/evaluation_plan.md`](docs/evaluation_plan.md).
- TF guidance:
  - photos and voice only (no video);
  - voice features from word timestamps;
  - a high / medium / low resonance rating recorded on every baseline attempt;
  - 9 distinct synthetic voices in the seed set;
  - model names and owners in the diagram, and pre- vs post-processing explained above.
