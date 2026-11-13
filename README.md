# Reminisce

Reminisce is a memory companion for brain health. Family members upload photos and voice notes about shared memories, and Reminisce turns them into a family-verified memory graph: who was there, where, when, and what happened. What relatives said is kept strictly apart from what models guess. On top of the graph, an adaptive recall session uses a learned recall model to pick which memory to cue next. Healthy people are our baseline and first real data. Early cognitive decline, including young-onset Alzheimer's, is the motivation. Reminisce is not a medical device and makes no diagnosis.

**Current state (end of Milestone 3):** the memory graph, a recall model trained on simulated sessions and tracked in W&B, a Vertex AI training job and pipeline, and the whole app on Cloud Run with monitoring; everything also runs locally with no credentials.

Harvard AC215 (Productionizing AI) · Milestone 3 · LLM track (RAG pipeline) · Raadhay Patel & Zani Xu

---

## Milestone 3 at a glance

- A **recall model** that predicts unaided recall, selected by a rule written before the experiments ran: [The recall model](#the-recall-model).
- **Experiments in Weights & Biases**, E1–E5, plus training on **Vertex AI** (a custom job and a pipeline): [Advanced training workflows](#advanced-training-workflows), [ML workflows](#ml-workflows).
- An **evaluation framework** and an adaptive session policy; the pre-registered policy lost, and the default changed post hoc: [Evaluation](#evaluation).
- The whole app on **Cloud Run** with Cloud SQL, public with synthetic data only: [Live deployment](#live-deployment), [Serverless deployment](#serverless-deployment).
- **Monitoring** in Cloud Logging and Cloud Monitoring, and a **model registry** in W&B and Vertex AI: [Production monitoring](#production-monitoring), [Model registry](#model-registry).
- A **real pilot**: 10 people, 50 memories (`data-v3`), kept out of the cloud: [Data](#data).

## Milestone 3 requirements checklist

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
| Model registry (TF ask) | W&B artifact `recall-logistic` with `candidate` / `production` aliases set only by the pipeline's gate; the production model is also in the Vertex AI Model Registry | [Model registry](#model-registry) |

---

## Live deployment

| Service | URL |
|---|---|
| App (frontend) | https://frontend-xrfclq4icq-ue.a.run.app |
| API (OpenAPI docs at `/docs`) | https://api-service-xrfclq4icq-ue.a.run.app |
| recall-service | https://recall-service-xrfclq4icq-ue.a.run.app |

The three services are public for the teaching staff; only synthetic data is in the cloud. Uploads are switched off there (`PUBLIC_DEMO=true`). The database is paused between grading sessions with `make cloud-pause`; if a page loads but shows no families, it is paused. Full guide: [`docs/deployment.md`](docs/deployment.md).

## Quick start (no API key needed)

Prerequisites: Docker Desktop (running), `make`, `git`, and [uv](https://docs.astral.sh/uv/).

```bash
make setup     # creates .env from .env.example (mock mode) and checks your tools
make run       # builds and starts all services; the first build takes a few minutes
open http://localhost:3000
```

`make run` is the whole pipeline in one command. It ingests the 3 seed families (24 memories, 25 photos, 12 voice notes), builds the memory graph and embeddings, then serves the app, with recall-service serving a small committed copy of the selected model. Mock mode replays real model outputs recorded in `data/cache/synthetic/`, so you see actual Whisper and gpt-5-mini results without a key.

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

The training, pipeline and cloud commands are in [MLOps how-tos](#mlops-how-tos).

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

## Architecture

The same containers run locally under Docker Compose and on Google Cloud. Boxes name the local service; the Cloud Run name is in the table below.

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
    subgraph pipeline["Ingestion (Raadhay) · Cloud Run jobs in the cloud"]
        COL["data-collector<br/>one-shot job<br/>validate · consent · register"]
        PROC["data-processor :8100"]
    end
    subgraph models["Models (behind models.py)"]
        W["OpenAI whisper-1<br/>transcript + word timestamps"]
        V["OpenAI gpt-5-mini-2025-08-07<br/>scene description"]
        X["OpenAI gpt-5-mini-2025-08-07<br/>event extraction"]
        E["BAAI/bge-small-en-v1.5<br/>fastembed, local, 384-d"]
    end
    PG[("PostgreSQL 17 + pgvector<br/>local container · Cloud SQL in the cloud")]
    subgraph app["App (Zani) · Cloud Run services in the cloud"]
        API["api-service :8000<br/>FastAPI · retrieval · uploads · sessions"]
        FE["frontend :3000<br/>React + nginx"]
        RS["recall-service :8200<br/>/predict · /model"]
    end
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
    GT --> SIM --> TR
    VX -->|runs| TR
    TR --> WB
    TR -->|register step| BK
    BK -->|production model| RS
    API & RS & PROC -.->|stdout| LOG
```

In the cloud the services listen on 8080, Postgres is Cloud SQL, the synthetic data and recorded model outputs are mounted read-only from GCS, and secrets come from Secret Manager. See [`docs/deployment.md`](docs/deployment.md). A step-by-step walk through one upload, the provenance rules and retrieval is in [`docs/architecture.md`](docs/architecture.md).

### Services

| Local name | Cloud Run name | Port (local) | What it does |
|---|---|---|---|
| `postgres` | — (Cloud SQL `reminisce-pg`; schema applied by job `db-init`) | 5433 (127.0.0.1 only) | PostgreSQL 17 + pgvector; schema from `db/init.sql` |
| `data-collector` | `data-collector` (job) | — | one-shot job: load and validate data, enforce consent, register uploads as `pending`, record the data version |
| `data-processor` | `data-processor` (service, private) and `data-processor-batch` (job) | 8100 (127.0.0.1 only) | process all pending uploads on startup, then `POST /process/{id}` for new ones |
| `api-service` | `api-service` (service) | 8000 (127.0.0.1 only) | REST API for the app; OpenAPI docs at http://localhost:8000/docs |
| `frontend` | `frontend` (service) | 3000 (127.0.0.1 only) | React app served by nginx; `/api/*` is proxied to api-service |
| `recall-service` | `recall-service` (service) | 8200 (127.0.0.1 only) | serves the recall model: `/health`, `/model`, `/predict` |
| `synthetic-generator` | — | — | CLI (compose profile `generate`, not in `make run`): generate, validate and label synthetic datasets; usually run on the host with `make synth` |
| `session-simulator` | — (runs inside the model-training image on Vertex AI) | — | CLI: simulated sessions from hidden ground truth (`make simulate`, `make simulate-to-db`) |
| `model-training` | — (Vertex AI custom job and every pipeline step) | — | CLI + image: trainer, experiments, evaluation |
| `ml-workflow` | — (Vertex AI Pipelines) | — | CLI: compiles and submits the Vertex AI pipeline |

All Cloud Run services and jobs listen on 8080 in the cloud. Compose health checks enforce the local startup order: postgres healthy → collector exits 0 → processor healthy (after its batch) → api healthy → frontend. recall-service starts before api-service, which does not wait for it to be healthy (the API falls back to the baseline without it).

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
| Photo description | OpenAI `gpt-5-mini-2025-08-07` | minimal reasoning, `detail="high"`, Structured Outputs | Cheap vision model; the strict schema allows scene fields only |
| Event extraction | OpenAI `gpt-5-mini-2025-08-07` | low reasoning, Structured Outputs | Reliable JSON with a claimed source per field |
| Embeddings | `BAAI/bge-small-en-v1.5` via fastembed | 384-d, cosine, local ONNX | Strong small retrieval model; runs on CPU with no torch, network or cost |
| Synthetic family text | OpenAI `gpt-5-mini-2025-08-07` (`GENERATOR_MODEL`) | low reasoning, Structured Outputs, prose only | Code fixes every fact; runs once per dataset, cached by content hash and versioned in DVC |
| Synthetic photos | OpenAI `gpt-image-2-2026-04-21` (seed set: `gpt-image-1`, now retired) | 1024², medium quality | Seed photos were generated once and committed; generated datasets go to DVC |
| Synthetic voices | OpenAI `gpt-4o-mini-tts-2025-12-15` | one distinct voice per speaker, scripts with fillers and pauses | Seed voices committed; generated ones go to DVC |
| Recall model (M3) | logistic regression (scikit-learn), C = 0.001 | 17 features from `reminisce_common/features.py`, trained on simulated sessions | Selected by a pre-stated rule over six model families; calibrated (test ECE 0.041) and simple. See [`docs/model_selection.md`](docs/model_selection.md) |

How a photo becomes a searchable memory (the RAG pipeline in eleven steps), the database schema and why ingestion is reproducible are in [`docs/architecture.md`](docs/architecture.md#the-rag-pipeline-in-eleven-steps).

---

## Data

| | Families | Memories | Photos | Voice notes | Stored in | DVC tag |
|---|---|---|---|---|---|---|
| Synthetic seed set | 3 | 24 | 25 | 12 | git (test fixtures) | (in git) |
| Synthetic generated, `v2` | 30 | 251 | 260 | 84 | DVC → private GCS bucket | `data-v2` |
| Real (team pilot) | 2 | 11 | 11 | 0 | DVC → private GCS bucket | `data-v2.1` |
| Real (pilot batch, `data-v3`) | 10 | 50 | 50 | 50 | DVC → private GCS bucket | `data-v3` |

- **Seed set** (`data/synthetic/families/`). Each seed family has a focal person (healthy baseline, mild decline, moderate decline) and 3–4 relatives. The seed data includes two hard cases on purpose: two relatives in `fam-okafor` upload the same citizenship ceremony as 1992 and 1993 (conflict detection), and in `fam-russo` the same person appears as "Grandpa Joe" and "Joseph Russo" (entity resolution).
- **Generated** (`data/synthetic/generated/`). Generated datasets add diversity and labeled hard cases at scale: same-event pairs (some with a conflicting year or place), aliases, near-miss pairs (different memories with the same people and place) and sparse items, plus single-uploader and friends-only families. The `v2` numbers above are from its real-model run (gpt-5-mini text, gpt-image-2 photos, gpt-4o-mini-tts voices; about $14.43); how generation and validation work is in [`docs/synthetic_data.md`](docs/synthetic_data.md).
- **Real, team pilot** (`data/raw/real/`). It follows [`docs/real_data_protocol.md`](docs/real_data_protocol.md): each of us told the story behind our own photos, and the other uploaded them as the "family member." Both of us consented. Photos were converted to JPEG with all metadata stripped.
- **Real, 10-person pilot batch** (`data/raw/real/`, `data-v3`). Each participant gave 5 photos, a written description of each and one recording talking through all five, cut into per-memory clips (67 min of speech in total). All 50 went through the intake CLI and were ingested with real models (100 of 100 media items, 0 failures); the responses are recorded in `data/cache/real` so the pilot replays in mock mode. Aggregates only (no content) in [`docs/examples/pilot_summary.md`](docs/examples/pilot_summary.md); how this batch differs from the standard protocol in [`docs/real_data_protocol.md`](docs/real_data_protocol.md#the-november-2026-pilot-batch-data-v3).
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

- **Consent.** The collector rejects real uploads without consent, and the intake CLI asks for consent per item. Per-family consent for model APIs (`allow_external_models`) defaults to false. In the team pilot only Zani's photos were sent to OpenAI; all 10 pilot-batch participants opted in.
- **Metadata stripping.** The intake CLI converts HEIC to JPEG and strips EXIF/GPS. Photos uploaded through the app are re-encoded from pixels only, so EXIF data such as GPS is never stored.
- **Family scoping.** Every query is scoped by `family_id`. DB helpers reject family-scoped SQL without a `family_id` parameter, API routes 404 on another family's resources, and tests check that retrieval never crosses families.
- **Real data never in git or in the cloud deployment.** It lives only in the private GCS bucket through DVC. Cloud Run loads synthetic data only (`REAL_IN_CLOUD=false`).
- **Ground truth is read only by the session simulator.** No ingestion or app container mounts it and no service reads it; only the session simulator does (also when the trainer's `simulate` and `policy` steps call it), so the system cannot learn its own simulator's assumptions.

---

## The recall model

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

**Chosen: logistic regression (C = 0.001).** LightGBM had the lowest log-loss, but logistic is within 0.005 of it and simpler. HLR failed the calibration gate (validation ECE 0.099 for its best tuned run, 0.120 untuned): its curve predicts near-certain recall right after a review, while simulated people level off below 1. Logistic beats the per-memory rate on validation AUC (0.664 vs 0.621).

**Test set, scored once:** AUC 0.633, log-loss 0.667, ECE 0.041 (8,612 cues). The simulator's own hidden probability scores AUC 0.725 on the same cues, so that is the most any model could reach.

---

## Evaluation

The framework is in `src/model-training/trainer/evaluate.py` and described in [`docs/evaluation_plan.md`](docs/evaluation_plan.md#milestone-3-the-scoring-framework). Every number below is from [`docs/m3_results.md`](docs/m3_results.md).

### Scoring one session

A report card per session: recall credit (unaided 1.0, hint 1 = 0.67, hint 2 = 0.33, hint 3 = 0.1, missed 0), hint cost, resonance shares, median latency, failed attempts, coverage, and a composite (0.6 × recall credit + 0.2 × high-resonance share + 0.2 × (1 − hint cost / 4); 0 if coverage is broken). Example (simulated `fam-okafor`, 7 cues): recall credit 0.667, hint cost 1.14, unaided 43%, **composite 0.629** (0.610 and 0.648 under the two alternative weightings).

### Scoring overall

Model quality: AUC, log-loss, Brier, ECE and a reliability curve on held-out families (above). Policy quality: adaptive vs. fixed-hint baseline vs. random on the same simulated people and seeds (14 held-out families × 10 seeds = 140 units, 30 sessions each), paired differences with bootstrap 95% CIs, by forgetting rule and by profile.

### Policy results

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

### Limits of the evaluation

- Simulated people are not real people. The comparison measures behaviour under our simulator's assumptions (three forgetting rules, a spacing effect, hint benefits).
- (family, seed) units from one family are not independent, so the CIs are somewhat narrow.
- The 10-person pilot has no recall attempts yet. The follow-up session ([`docs/collection/followup_session.md`](docs/collection/followup_session.md)) produces the first real ones, as a sanity check rather than evidence.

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

Cloud settings come from `.env` (`GCP_PROJECT`, `GCP_REGION`, `GCS_BUCKET`) and [`src/deployment/config.env.example`](src/deployment/config.env.example) (copy to `config.env` to override). The scripts are in [`src/deployment/scripts/`](src/deployment/scripts/), one per make target ([`src/deployment/README.md`](src/deployment/README.md)).

```bash
make gcp-bootstrap && make gcp-db   # once: APIs, service accounts, secrets, Cloud SQL + schema
make deploy                         # build, push, upload data, jobs, ingest, services
make deploy STEP=services           # redeploy only the services (e.g. after a new production model)
make gcp-monitoring                 # metrics, dashboard, alert
make smoke-cloud                    # curl every deployed service
make cloud-pause / make cloud-resume
make cloud-teardown                 # delete everything except the bucket (asks first)
```

- `STEP` is one of `build`, `data`, `services`, `jobs`, `ingest`. Images are tagged with the git commit; `IMAGE_TAG=<commit> make deploy` redeploys images built earlier.
- `make deploy` reads each service's current min-instances and keeps it, so a redeploy does not undo `demo-warm`.
- `make demo-warm` keeps one instance of frontend, api-service and recall-service running (no cold starts; about $1.40/day idle). `make demo-cold` scales them back to zero.
- `make cloud-pause` stops Cloud SQL (about $0.30/day while running), the only resource that costs money while idle.

Details, the service accounts and the cost table: [`docs/deployment.md`](docs/deployment.md).

### ML workflows

```bash
make pipeline-local     # simulate → featurize → train → evaluate → register, locally, W&B offline
make pipeline-compile   # rewrite src/ml-workflow/pipeline.yaml (CI checks it compiles)
make pipeline-run       # submit to Vertex AI Pipelines (root gs://$GCS_BUCKET/pipeline-root)
```

Every step is a container step running one `trainer` subcommand in the model-training image, so `make pipeline-local` runs the exact same commands with no credentials. Follow a cloud run in the Console (Vertex AI → Pipelines) or with `uv run --project src/ml-workflow --frozen python src/ml-workflow/run.py status <name>`.

**The register gate.** The register step promotes to `production` only if the model beats the per-memory baseline on validation AUC and its ECE is within 0.05; otherwise it registers `candidate` and says why. Run `reminisce-recall-20261111232249` passed (val AUC 0.664 vs per-memory 0.621, ECE 0.023) and was promoted.

### Production monitoring

- **What is monitored:** Cloud Run request counts by status class, latency p95 and instances; four log-based metrics (`reminisce_errors`, `recall_prediction_latency`, `recall_predicted_p`, `adaptive_fallback`); one alert on api-service 5xx (more than 5 in 5 minutes).
- **Logs:** Cloud Console → Logging → Logs Explorer; ready-made queries in [`docs/monitoring.md`](docs/monitoring.md). Locally: `make logs` and `logs/<service>.jsonl`.
- **Dashboard:** Cloud Console → Monitoring → Dashboards → "Reminisce (M3)" (7 charts).
- **Alert e-mails** go to the team's gcloud account; `make gcp-monitoring` creates the channel.
- **Experiments:** the W&B project above.

Set up with `make gcp-monitoring` (safe to re-run). Request logs carry the path only; no memory text, name or query string is logged.

### Model registry

- **W&B artifact `recall-logistic`** with aliases `candidate` and `production`. Only the pipeline's register step sets them, through the gate above.
- **Production = `recall-logistic:v18`**, from pipeline run `reminisce-recall-20261111232249` / W&B run `45xet5bd`. Its files are at `gs://reminisce-dvc-rmz/models/recall/logistic-sim-61252b2a-da44f9-45xet5bd/`, and `make deploy` pins recall-service to that folder through the `production.json` pointer.
- `GET /model` on recall-service reports the registry alias and version (`production`, `v18`), the W&B run and the data version.
- **Vertex AI Model Registry:** the same model is uploaded as `reminisce-recall`, model ID `6039206154024779776`, version 1. It is a registry entry only: recall-service serves the model, and no Vertex endpoint is deployed. The upload command is in [`src/ml-workflow/README.md`](src/ml-workflow/README.md).
- Locally, recall-service serves a small committed copy of the selected model from `models/release/recall/`, so a fresh clone needs no W&B or GCP.

---

## API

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

Key endpoints:

- Both services: `GET /` returns the service name and where to start. recall-service answers `{"service": "recall-service", "docs": "/docs", "health": "/health", "model": "/model"}`; api-service answers the same with `"families": "/families"` in place of `/model`.
- recall-service: `GET /health`, `GET /model`, `POST /predict`.
- api-service, Milestone 3: `GET /families/{id}/adaptive/next-cue`, `GET /families/{id}/recall-predictions`, and `kind: "adaptive"` sessions. If recall-service is down, slow or failing, the next-cue falls back to the baseline (`policy: baseline_fallback`).
- api-service, Milestone 2: families, memories, retrieval, uploads, baseline sessions, and `GET`/`POST /families/{id}/duplicate-candidates`.

The Milestone 3 endpoints, with request and response examples: [`docs/api.md`](docs/api.md). Every endpoint is in the OpenAPI docs at `/docs` on each service.

### API tests

- `src/api-service/tests/`: `test_adaptive.py` (adaptive sessions with recall-service mocked, the baseline fallback, public demo mode), `test_api.py` (integration tests against Postgres, including the baseline session flow and `GET /`), `test_duplicates.py` (duplicate candidates, never across families), `test_hints.py` (the baseline hint ladder uses only verified, undisputed facts).
- `src/model-deploy/tests/test_service.py`: recall-service `/`, `/health`, `/model` and `/predict` with a locally saved model.
- Run them with `make test` (models mocked, Postgres in Docker). They run in CI on every push: [`.github/workflows/ci.yml`](.github/workflows/ci.yml) has a matrix over all 9 Python services.
- `make smoke-cloud` checks the live services: `/health`, `/model`, `/predict` and the adaptive next-cue.

---

## Evidence

| Screenshot | What it shows |
|---|---|
| [`m3_wandb_run.png`](docs/screenshots/m3_wandb_run.png) | W&B run 45xet5bd overview: the pipeline's training run, its command and hardware |
| [`m3_wandb_experiments.png`](docs/screenshots/m3_wandb_experiments.png) | The W&B project run table: 77 runs grouped E1–E5, final, train |
| [`m3_curl_cloud.png`](docs/screenshots/m3_curl_cloud.png) | `make smoke-cloud` against Cloud Run: `/health`, `/model` with production v18, `/predict`, adaptive next-cue |
| [`app_running.png`](docs/screenshots/app_running.png) | Memory Graph tab (Milestone 2): memories, people, fact badges, the data version in the footer |
| [`app_search.png`](docs/screenshots/app_search.png) | Search tab (Milestone 2): ranked results with cosine scores and the retrieved chunk text |
| [`docker_compose_ps.png`](docs/screenshots/docker_compose_ps.png) | `docker compose ps -a` after `make run` (Milestone 2) |

The command that reproduces each one: [`docs/screenshots/README.md`](docs/screenshots/README.md). Other evidence: pipeline logs in [`docs/examples/logs/`](docs/examples/logs/), results in [`docs/m3_results.md`](docs/m3_results.md).

---

## Design decisions and security

- **Decisions.** Milestone 3 decisions, one line each with alternatives: [`docs/decisions_m3.md`](docs/decisions_m3.md). Milestone 2 decisions (pgvector instead of ChromaDB, one memory = one chunk, verified facts only from families, the 0.94 event-match threshold, and more): [`docs/architecture.md`](docs/architecture.md#design-decisions-milestone-2).
- **Secrets.** Nothing secret is committed. Locally the OpenAI key comes from `.env` and is only needed with `MOCK_MODELS=false`. On Cloud Run and Vertex AI there is no key file: each runs as its own least-privilege service account (`reminisce-run`, `reminisce-train`), and secrets come from Secret Manager. The cloud runs in mock mode and holds no OpenAI key.
- **Exposure.** Locally every host port is bound to `127.0.0.1` only. In the cloud, `frontend`, `api-service` and `recall-service` are public with synthetic data only and uploads off; `data-processor` requires IAM.
- **Uploads.** Type and size checks, photos re-encoded from pixels only, files stored by content hash.
- Full details (credentials, uploads, nginx headers, dependency audit, non-root containers): [`docs/architecture.md`](docs/architecture.md#credentials-and-security). Cloud identity and access: [`docs/deployment.md`](docs/deployment.md). What is logged and monitored: [`docs/monitoring.md`](docs/monitoring.md).

---

## Repository layout

```
db/init.sql                  schema (the memory graph)
src/common/                  shared package: config, db, logging, embeddings, schemas, storage, features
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

## Milestone history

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

- **A recall model.** Six model families (constant, per-memory rate, logistic regression, LightGBM, MLP, half-life regression written out in numpy), one feature function shared by training and serving (`reminisce_common/features.py`), split by family. Selected: logistic regression. See [The recall model](#the-recall-model).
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

A study guide for the Q&A: [`docs/m2_walkthrough.md`](docs/m2_walkthrough.md).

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

---

## Limits and next steps

**Limits now.**

- The recall model is trained and evaluated on simulated people only. Its test AUC (0.633) is below the simulator's own ceiling (0.725).
- The adaptive default (selection only) was chosen post hoc, and its gain is not distinguishable from zero for power-law families or healthy-baseline people.
- The pilot has no recall attempts yet, so nothing real checks the simulator.
- The app has no login yet; that is why the cloud holds only synthetic data and uploads are off.

**Next steps (Milestones 4 and 5).**

- Milestone 4 (frontend): remote collection through the deployed app (participants upload their own photos and voice notes, with the same consent questions and metadata stripping on the server); a family verification flow for unverified facts and duplicate candidates; the adaptive session as the main screen.
- The pilot follow-up session ([`docs/collection/followup_session.md`](docs/collection/followup_session.md)): the first real recall attempts, as a check on the simulator and the model.
- Confirm the post-hoc default (selection only, start at the open prompt) on fresh simulated people and on the pilot follow-up sessions, and decide whether a score that also rewards fewer failed attempts should bring back hint starts ([`docs/m3_results.md`](docs/m3_results.md)).
- Model migration (M4): `gpt-5-mini-2025-08-07` shuts down on December 11, 2026. Move the processor's photo description and extraction (`VLM_MODEL`, `EXTRACTION_MODEL`) to a supported model, then re-warm the recorded-response cache (`make warm-cache`).
- Privacy: local `faster-whisper` so real voice notes never leave our infrastructure.
- Linking in three bands (M4): auto-link when certain, ask the family in the middle band, keep separate below it.
- Milestone 5: drift monitoring against the training distribution, Kubernetes with manual scaling, CI/CD on merge to `main`, and retraining gated on the same evaluation rule.
