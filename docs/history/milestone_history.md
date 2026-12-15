# Milestone history

Moved from the top-level README at the end of Milestone 5; kept for the record. The current state of the project is in the [README](../../README.md).

## Plan at the end of Milestone 4, and what happened

| Planned for Milestone 5 | Outcome |
|---|---|
| Kubernetes (GKE) with manual scaling; CD from `main` to Kubernetes | done ([Deploying to Kubernetes](../../README.md#deploying-to-kubernetes-gke)); CD runs on every green push to `main` ([first run](https://github.com/raadhayp/ac215_Reminisce/actions/runs/49628608372)) |
| Coverage gate at 70% | raised to 80% on every Python suite, the Pulumi program and the frontend |
| Login and per-family accounts, so participants can upload through the cloud app | accounts and private families done; cloud uploads left off on the public demo by design |
| Retraining triggered by new data, gated by the same rule | `retrain.yml` ([first run](https://github.com/raadhayp/ac215_Reminisce/actions/runs/49636806414); the gate kept the production model) |
| Drift monitoring on predicted p; calibrate on real data | not done; not required for M5 (TF, 12/04) |
| Linking in three bands; wave 3 of the follow-up; method checks | not done; in [Next steps](../../README.md#next-steps) |

## Milestone 4 at a glance

- **A redesigned, mobile-first frontend** with two roles: *Family* (Upload, Review, Memories, Ask, Search) and *Sessions* (Session, Progress, Schedule); light and dark themes; 0 axe violations: [Screenshots](../../README.md#evidence), [`docs/design_frontend.md`](../design_frontend.md).
- **Ask**, a chat-style view: answers come only from the family's memories, cite them, and open the cited memory; a recorded or template answer when no model may be called: [`docs/api.md`](../api.md#ask-grounded-questions-with-citations).
- **Review**: family members confirm or reject what the models suggested; a confirmation becomes a verified fact credited to them, and the reviewer can undo it; an unknown name can be merged into someone already listed; a voice note marked as the wrong photo is detached from that memory; duplicate memories and disagreements are listed for a decision: [`docs/api.md`](../api.md#family-review-and-upload-consent).
- **Progress and Schedule** for caregivers and clinicians: a report card per practice session, memory by memory, and a suggested next session from spacing, coverage and the recall model: [`docs/api.md`](../api.md#practice-progress-and-scheduling).
- **Tests, CI and CD**: unit, integration and system tests for the API and the frontend (Playwright on desktop and phone with an accessibility check), a 50% coverage gate per service, and deploy to Cloud Run after CI passes: [Testing](../../README.md#testing), [`docs/testing.md`](../testing.md).
- **10× synthetic data** (v3: 299 families) written by three LLM providers with a persona engine, and the experiments rerun on 332 simulated people: the selected recall model changed from logistic regression to an MLP: [`docs/synthetic_data.md`](../synthetic_data.md), [`docs/examples/experiments_v2_v3.md`](../examples/experiments_v2_v3.md).
- **Real follow-up sessions**: the 10-person pilot saw their photos again after 18–21 days; a justified protocol, a local scoring pipeline, and rows scored by two models with a rubric cross-check (not human-reviewed): [`docs/collection/followup_protocol_variants.md`](../collection/followup_protocol_variants.md), [`docs/collection/followup_results.md`](../collection/followup_results.md).
- **Bug fixes** for every confirmed bug from the end of Milestone 3, plus consent on app uploads and a photo/voice mismatch check: [`docs/history/decisions_m4.md`](decisions_m4.md).

## Milestone 4 requirements checklist

Every item in the Milestone 4 spec and every request from our TF, and where it is.

| Requirement | Source | How we met it | Where |
|---|---|---|---|
| Design doc: UI mock-ups / wireframes from MS1/MS2 plus the primary user flows | spec, deliverable 1 | M1 mock-up, M2 and M4 screenshots side by side; three flows step by step, each step with its API call | [`docs/design.md` §2](../design.md#2-users-and-primary-flows) |
| Design doc: solution architecture | spec | component diagram + responsibilities table | [§3](../design.md#3-solution-architecture) |
| Design doc: technical architecture (technologies, frameworks, patterns) | spec | technology-and-why table; patterns: pure steps, provenance layer, mock/replay, fallback, shared feature/scoring code | [§4](../design.md#4-technical-architecture) |
| Design doc: data-flow diagram (ingestion → preprocessing → model/inference → API → frontend) | spec | mermaid data-flow diagram | [§5](../design.md#5-data-flow-diagram) |
| Design doc: sequence diagram for a primary flow | spec | four: upload → processor → graph; adaptive cue → recall-service → fallback; Ask → retrieval → LLM → citations; CD deploy | [§6](../design.md#6-sequence-diagrams) |
| Design doc: API contract summary | spec | every route with method, request and response; OpenAPI at `/docs` | [§7](../design.md#7-api-contract-summary), [`docs/api.md`](../api.md) |
| Design doc: code organization separating frontend, backend and data science | spec | `src/frontend`, backend services, data-science services, one shared package | [§13](../design.md#13-code-organization), [Repository layout](../../README.md#repository-layout) |
| A 5–15 page design document | TF, 11/20 | about 13 pages | [`docs/design.md`](../design.md) |
| One unified story (brain health across the spectrum; healthy baseline; dementia as motivation) | TF, 11/20 | the opening of the design doc and of this README | [§1](../design.md#1-problem-and-one-story) |
| Why the data is hard to get; how it was synthesized and matched; model selection | TF, 11/20 | | [§8](../design.md#8-why-the-data-is-hard-to-get), [§9](../design.md#9-how-the-data-was-synthesized-and-matched), [§10](../design.md#10-model-selection) |
| Frontend connected to the API, end to end, running locally | spec, objective 2 | every view calls the API through nginx `/api`; the browser tests drive it | [`src/frontend/`](../../src/frontend/), [Screenshots](../../README.md#evidence) |
| LLM track: chat-style interface with typed responses and citations | spec, objective 2 | Ask: input box, suggested questions, answer with "Memories used" citations that open the memory; typed (not streamed) answers | [`m4_ask_desktop.png`](../screenshots/m4_ask_desktop.png), [`src/frontend/src/tabs/AskTab.jsx`](../../src/frontend/src/tabs/AskTab.jsx) |
| Usability: clean responsive layout (desktop required, mobile optional) | spec | mobile first: bottom tab bar under 1000px, side navigation above; checked at 375, 768 and 1440px | [`docs/design_frontend.md`](../design_frontend.md) |
| Loading indicators; visible error and empty states | spec | `Skeleton` and busy buttons; `ErrorState` with retry; `Empty` with a next step, in every data view (unit-tested) | [`src/frontend/src/components/States.jsx`](../../src/frontend/src/components/States.jsx) |
| Screenshot or short demo of the frontend talking to the API | spec | 22 screenshots (every view, phone + desktop, dark mode); the demo path in the slides | [Evidence](../../README.md#evidence), [`docs/screenshots/`](../screenshots/README.md) |
| README: components, setup, usage | spec, deliverable 2 | this file | [Quick start](../../README.md#quick-start-no-api-key-needed), [Architecture](../../README.md#architecture) |
| Frontend containerized with the API and the earlier services | spec | `src/frontend/Dockerfile` (Vite build → nginx) in `docker-compose.yml` | [Services](../../README.md#services) |
| Frontend at a documented local URL, API at its port | spec | http://localhost:3000 and http://localhost:8000 (`/docs`) | [Quick start](../../README.md#quick-start-no-api-key-needed) |
| Deployment-ready: one command, frontend↔backend locally, no manual configuration | spec, overview | `make setup && make run` (mock mode, no key) | [Quick start](../../README.md#quick-start-no-api-key-needed) |
| CI: build and lint on every push or PR (GitHub Actions) | spec, deliverable 3 | jobs `lint` (ruff), `frontend` (ESLint + build), `docker` (every image) | [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml) |
| CI: unit, integration and system tests with results reported | spec | `test` (9 Python services vs Postgres), `frontend` (Vitest), `e2e` (Playwright + HTTP system tests on the compose stack), `generated-e2e`; JUnit for every suite; a summary table on the run page | [`docs/testing.md`](../testing.md#ci) |
| Unit tests | spec, deliverable 4 | 422 Python tests across 9 services, 125 Vitest tests | [Testing](../../README.md#testing) |
| Integration tests | spec | API routes through `TestClient` against a real Postgres + pgvector; full processor ingest; model trained and served | [`docs/testing.md`](../testing.md#suites) |
| System tests covering user flows | spec | 11 browser flows × desktop and phone (upload, review, memories, search, Ask, sessions, schedule, progress) and 6 HTTP flows | [`src/frontend/e2e/`](../../src/frontend/e2e/), [`tests/system/`](../../tests/system/) |
| Unit and end-to-end tests for both the API and the frontend | spec, objective 4 | API: pytest + HTTP system tests; frontend: Vitest + Playwright | [Testing](../../README.md#testing) |
| Coverage reports in CI, at least 50% on API and backend | spec | `--cov-fail-under=50` per service; api-service 98%, all backend services 69–99%; frontend 97.0% | [Testing](../../README.md#testing) |
| Test documentation: tools and how to run tests manually | spec, deliverable 5 | strategy, suites, tools, commands, CI and CD | [`docs/testing.md`](../testing.md) |
| Contributor view and clinician/caregiver view | TF, 11/20 | role switch: Family (contributor) and Sessions (session, progress, schedule) | [`m4_review_desktop.png`](../screenshots/m4_review_desktop.png), [`m4_progress_desktop.png`](../screenshots/m4_progress_desktop.png) |
| Basic scheduling | TF, 11/20 | Schedule view: suggested date, memories due with reasons, plan / start / done / cancel | [`m4_schedule_desktop.png`](../screenshots/m4_schedule_desktop.png) |
| CD pulled into M4 (deploy on merge) | TF, 11/20 | `cd.yml`: after CI passes on `milestone4`, deploy to Cloud Run via Workload Identity Federation, then a smoke test | [Milestone 4 CI and CD](#milestone-4-ci-and-cd-cloud-run), [`.github/workflows/cd.yml`](../../.github/workflows/cd.yml) |
| A family review flow for unverified facts and duplicates | promised at M2 | Review view + API | [`docs/api.md`](../api.md#family-review-and-upload-consent) |
| Show the complete user experience | M3 feedback | three flows in the design doc, the demo path in the slides | [§2](../design.md#2-users-and-primary-flows) |
| Slides for the 15-minute presentation | spec, evaluation | slide-by-slide content, demo script and a Q&A crib | [`docs/presentation/m4_slides_content.md`](../presentation/m4_slides_content.md) |

## Milestone 3 feedback addressed

| Feedback | What changed | Where |
|---|---|---|
| Scale the synthetic data about 10×, with writers other than GPT | v3: 299 families (10× v2; 1 of 300 dropped by the checks), text written by OpenAI, Anthropic and Google models ($1.37), a persona per uploader; 332 simulated people, 403,264 simulated cues; E1–E5 rerun, E3 as four parallel Vertex AI jobs; the selected model changed to an MLP | [`docs/synthetic_data.md`](../synthetic_data.md), [`docs/examples/experiments_v2_v3.md`](../examples/experiments_v2_v3.md) |
| Run the follow-up sessions | 10 pilot participants re-cued after 18–21 days; protocol justified against five variants with a wave-3 A/B plan; local transcription, a first scoring pass, a blind second-model pass and rubric adjudication (no human review) | [`docs/collection/`](../collection/followup_results.md) |
| Show the W&B results | v2-vs-v3 comparison page and the W&B project; a W&B slide | [`docs/examples/experiments_v2_v3.md`](../examples/experiments_v2_v3.md), [W&B](../../README.md#the-recall-model) |
| Show how the frontend connects to the models | each view's API call and model path, in the design doc and the demo | [`docs/design.md` §2 and §6](../design.md#6-sequence-diagrams) |
| Logging and monitoring | two new log-based metrics for Ask; the monitoring slide | [`docs/monitoring.md`](../monitoring.md) |
| Concise answers in Q&A | a two-sentence crib for about 25 likely questions | [`docs/presentation/m4_slides_content.md`](../presentation/m4_slides_content.md#qa-crib-two-sentences-each) |

## Milestone 4 CI and CD (Cloud Run)

- **CI** ([`.github/workflows/ci.yml`](../../.github/workflows/ci.yml)) runs on every push and pull
  request: lint, the 9 Python suites against Postgres with JUnit and a **50% line-coverage
  gate per service**, the frontend (ESLint, Vitest with coverage, build), every Docker image,
  the generated-dataset ingest, and the browser + HTTP system tests on the full compose stack
  in mock mode. A summary table of tests and coverage per suite goes on the run page.
- **CD** ([`.github/workflows/cd.yml`](../../.github/workflows/cd.yml)) runs when CI succeeds on a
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

## Milestone 3 at a glance

- A **recall model** that predicts unaided recall, selected by a rule written before the experiments ran: [The recall model](../../README.md#the-recall-model).
- **Experiments in Weights & Biases**, E1–E5, plus training on **Vertex AI** (a custom job and a pipeline): [Advanced training workflows](../../README.md#advanced-training-workflows), [ML workflows](../../README.md#ml-workflows).
- An **evaluation framework** and an adaptive session policy; the pre-registered policy lost, and the default changed post hoc: [Evaluation](../../README.md#evaluation).
- The whole app on **Cloud Run** with Cloud SQL, public with synthetic data only: [Live deployment](../../README.md#live-deployment), [Serverless deployment](../../README.md#serverless-deployment).
- **Monitoring** in Cloud Logging and Cloud Monitoring, and a **model registry** in W&B and Vertex AI: [Production monitoring](../../README.md#production-monitoring), [Model registry](../../README.md#model-registry).
- A **real pilot**: 10 people, 50 memories (`data-v3`), kept out of the cloud: [Data](../../README.md#data).

## Milestone 3 requirements checklist

| Spec item | How we met it | Where |
|---|---|---|
| Experiment tracking with W&B | 77 runs in project `raadhaypatel-work/reminisce-recall`. Every run logs config, data version, git commit, metrics, calibration plot, feature weights and the model artifact (`src/model-training/trainer/tracking.py`) | [Advanced training workflows](../../README.md#advanced-training-workflows), [The recall model](../../README.md#the-recall-model) |
| Serverless training on Vertex AI, reproducible | `make train-vertex` creates a custom job from a committed config; the image is tagged with the git commit and the dataset carries a version ID | [`src/model-training/vertex/job.yaml`](../../src/model-training/vertex/job.yaml), [Advanced training workflows](../../README.md#advanced-training-workflows) |
| Multi-GPU training | Not applicable: a linear model on ~23k training rows trains in seconds on one CPU, and no model family uses a GPU | [Advanced training workflows](../../README.md#advanced-training-workflows) |
| Model and API on Cloud Run | Four Cloud Run services and three Cloud Run jobs, deployed by `make deploy` | [Live deployment](../../README.md#live-deployment), [Serverless deployment](../../README.md#serverless-deployment) |
| Vertex AI pipeline (preprocess, train, evaluate) | `simulate → featurize → train → evaluate → register` in [`src/ml-workflow/`](../../src/ml-workflow/); run `reminisce-recall-20261111232249` succeeded | [ML workflows](../../README.md#ml-workflows) |
| Monitoring with Cloud Logging | JSON logs Cloud Logging reads natively, four log-based metrics, dashboard "Reminisce (M3)", one alert | [Production monitoring](../../README.md#production-monitoring), [`docs/monitoring.md`](../monitoring.md) |
| Working API exposing predictions, documented and tested | recall-service `/predict` and `/model`; api-service adaptive endpoints; OpenAPI at `/docs`; tests in CI | [API](../../README.md#api), [`docs/api.md`](../api.md) |
| README how-tos, M3 additions highlighted | This README: [Milestone 3 at a glance](#milestone-3-at-a-glance), [MLOps how-tos](../../README.md#mlops-how-tos), [Milestone 3 changes in detail](#milestone-3-changes-in-detail) | this file |
| Evidence screenshots | W&B run, W&B run table, `make smoke-cloud` against Cloud Run, plus the Milestone 2 ones | [Evidence](../../README.md#evidence) |
| Model registry (TF ask) | W&B artifacts `recall-logistic` (M3) and `recall-mlp` (M4, production) with `candidate` / `production` aliases set only by the pipeline's gate; the production model is also in the Vertex AI Model Registry | [Model registry](../../README.md#model-registry) |

## Recall model details (Milestone 3)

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

**Experiments** (all in W&B, results in [`docs/examples/experiments.md`](../examples/experiments.md)):

| | Question | Result |
|---|---|---|
| E1 | Which model family? Constant, per-memory rate, logistic regression, LightGBM, MLP, half-life regression (HLR, written in numpy) | Logistic 0.665 / MLP 0.666 / LightGBM 0.651 validation AUC; per-memory 0.621; HLR ECE 0.120 |
| E2 | Which features matter? | Logistic log-loss: counts only 0.634 → + memory features 0.627 → + graph connectivity 0.625 → + last hint level 0.625. Connectivity helps a little: 0.6269 → 0.6252 |
| E3 | Tuning, 41 grid-sweep runs | Best log-loss: LightGBM 0.6204, MLP 0.6226, logistic 0.6247, HLR 0.6878 |
| E4 | Wrong forgetting assumptions (train on exponential families only) | Logistic keeps its calibration on power-law families (ECE 0.013), loses some on retrograde-gradient ones (0.061); HLR is miscalibrated everywhere (ECE 0.09–0.15) |
| E5 | More data | Logistic validation AUC: 25% of training families 0.637 → 50% 0.660 → 100% 0.664. Gains flatten after half the families |

**W&B run count.** The project [`raadhaypatel-work/reminisce-recall`](https://forge.coreweave.com/wandb/raadhaypatel-work/reminisce-recall) has 77 runs: 73 experiment runs (E1–E5, including the 41 sweep runs in E3), the final test run, and 3 training runs (a local HLR smoke run, the Vertex custom job [9woze0uo](https://forge.coreweave.com/wandb/raadhaypatel-work/reminisce-recall/runs/9woze0uo), and the pipeline's [45xet5bd](https://forge.coreweave.com/wandb/raadhaypatel-work/reminisce-recall/runs/45xet5bd)).

**Selection rule** ([`docs/model_selection.md`](../model_selection.md), committed before E1–E3 ran): lowest validation log-loss among each family's best tuned run; ECE at most 0.05; within 0.005, the simpler model wins (HLR < logistic < MLP < LightGBM); the winner must beat the per-memory rate on AUC.

**Chosen in M3: logistic regression (C = 0.001)** (replaced by an MLP in M4, see [The recall model](../../README.md#the-recall-model)). LightGBM had the lowest log-loss, but logistic is within 0.005 of it and simpler. HLR failed the calibration gate (validation ECE 0.099 for its best tuned run, 0.120 untuned): its curve predicts near-certain recall right after a review, while simulated people level off below 1. Logistic beats the per-memory rate on validation AUC (0.664 vs 0.621).

**Test set, scored once:** AUC 0.633, log-loss 0.667, ECE 0.041 (8,612 cues). The simulator's own hidden probability scores AUC 0.725 on the same cues, so that is the most any model could reach.

## Evaluation details (Milestone 3)

The framework is in `src/model-training/trainer/evaluate.py` and described in [`docs/evaluation_plan.md`](../evaluation_plan.md#milestone-3-the-scoring-framework). Every number below is from [`docs/history/m3_results.md`](m3_results.md).

### Scoring one session (Milestone 3)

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
- The 10-person pilot has no recall attempts yet. The follow-up session ([`docs/collection/followup_session.md`](../collection/followup_session.md)) produces the first real ones, as a sanity check rather than evidence.

## Milestone 2 feedback addressed

| Feedback | What changed | Where |
|---|---|---|
| Automate the synthetic data workflow | One command runs plan → write → media → truth → validate; each step also runs alone, from files to files, ready to be a Vertex AI component | `src/synthetic-generator/`, `make synth` |
| Expand dataset diversity | Config targets for 12 cultural backgrounds, homes in and outside the US, birth decades 1930s–2000s, 5 family structures, 12 themes, 4 life periods; stratified sampling hits them | `configs/synthetic/v2.yaml`, [`docs/synthetic_data.md`](../synthetic_data.md) |
| Systematic validation for quality and consistency | 11 checks (schema, consistency, narrative, life period, near-duplicates, isolation per family and per dataset, clinical wording, template collapse, coverage, hard cases); failing families are rewritten or dropped; `report.md` per dataset | `generator/checks.py`, [`docs/examples/synthetic_report_v2.md`](../examples/synthetic_report_v2.md) |
| Structured memory collection pipelines | Intake CLI replaces hand-edited YAML; it enforces consent and privacy and validates with the collector's own rules | `src/data-collector/intake.py`, [`docs/real_data_protocol.md`](../real_data_protocol.md) |
| Efficient data management, keep growing and organizing | Generated and real data side by side in GCS through DVC; per-dataset folders; a version ID that names every part loaded | [`docs/data_versioning.md`](../data_versioning.md) |
| TF: git is not the data repository | Only the 3 seed families (CI fixtures) stay in git; everything generated goes to DVC | `.gitignore`, `make synth-push` |
| TF: scale synthetic data now, line up ~10 real people | v2 config with 30 families (300 is one number). Real collection done: 10 participants, 50 memories with photo, description and voice, consented, ingested with real models and versioned as `data-v3`; a follow-up session protocol for real recall data | `configs/synthetic/`, [`docs/collection/`](../collection/), [`docs/examples/pilot_summary.md`](../examples/pilot_summary.md) |
| Q&A: "what if someone has no family?" | Generated data includes single-uploader and friends-only families | `structures` in `configs/synthetic/v2.yaml` |
| Q&A: "if you re-ingest, how do I know embeddings don't change?" | `make repro-check` ingests twice from an empty database and compares every chunk's text hash and embedding, and checks a committed baseline | `scripts/repro_check.py`, [`docs/examples/repro/`](../examples/repro/) |
| Q&A: "biggest weakness?" (threshold set from ~6 scores) | Labeled same-event and near-miss pairs measured with the processor's own code; the date rule tightened from the data; borderline pairs logged for families to label | `scripts/calibrate_threshold.py`, [`docs/examples/threshold_calibration.md`](../examples/threshold_calibration.md), [`docs/architecture.md`](../architecture.md#borderline-pairs-logged-not-acted-on) |
| Q&A: concise answers on scaling | A short crib of likely questions with two-sentence answers | [`docs/synthetic_data.md`](../synthetic_data.md#qa-notes-two-sentences-each) |

## Milestone 3 changes in detail

Milestone 3 had two parts: the Milestone 2 feedback fixes, then the recall model and the cloud.

**Part 1: Milestone 2 feedback fixes**

- **Synthetic data generator** (`src/synthetic-generator`, `make synth`): config-driven, seeded generation of families with photos, voice notes, labeled hard cases and hidden ground truth; 11 automatic quality checks with retries; a report per dataset. Details: [`docs/synthetic_data.md`](../synthetic_data.md).
- **Generated data lives in DVC, not git.** New layout under `data/{synthetic,ground_truth,cache}/generated/`; only the 3 hand-built seed families stay in git, as test fixtures. `SYNTHETIC_SETS=seed,generated` loads generated data; the default run is unchanged.
- **New data version ID**: `syn-<seed>+gen-<generated|none>+real-<real|none>`. See [`docs/data_versioning.md`](../data_versioning.md).
- **Real-memory intake CLI** (`make intake`): consent per item, HEIC to JPEG, EXIF/GPS stripping, duplicate checks, name-free status, one-command DVC publish. Participant kit and Ed recruiting post in [`docs/collection/`](../collection/).
- **Real pilot: 10 people, 50 memories (`data-v3`).** See [Data](../../README.md#data). The planned follow-up session that turns it into recall data is in [`docs/collection/followup_session.md`](../collection/followup_session.md). Real data stays out of the cloud deployment.
- **Shared validator**: the file formats, consistency checks and life-period rule moved into `reminisce_common`, so the collector and the generator validate data the same way.
- **Schema**: `media_items.source` allows `generated`, and generated data has its own model-response cache (`data/cache/generated/`). Run `make clean` once to recreate the database.
- **CI**: the generator is in the test matrix, and a new job generates a small dataset and ingests it end to end with the real containers.
- **Reproducibility check** (`make repro-check`): ingests the seed set twice from scratch and fails if any chunk or embedding drifts. See [Reproducible ingestion](../architecture.md#reproducible-ingestion).
- **Threshold calibration** (`make calibrate`): precision and recall of the event-match threshold on labeled same-event and near-miss pairs, in [`docs/examples/threshold_calibration.md`](../examples/threshold_calibration.md). Similarity alone cannot separate them (same-event 0.864–0.974, near-miss 0.897–0.962), so the threshold stays at 0.94 and dates do the separating.
- **Stricter date rule for linking**: two dates that are both a year or finer must be within 1 year (was 2); decades keep 2. Near-miss false merges on the v2 (real-model run) pairs drop from 3/9 to 1/9, with 6/9 duplicates still linked; the 1992/1993 citizenship conflict still links and is flagged.
- **Same photo, two relatives**: the same file uploaded by another family member is now kept as their own account (it used to be dropped), and a perceptual hash links the same photo when dates are compatible.
- **Duplicate candidates**: unlinked pairs at or above 0.92 that share a person, or the same photo with distant dates, are logged to `duplicate_candidates`; families can review them through `GET`/`POST /families/{id}/duplicate-candidates`. Nothing acts on decisions yet; they are labeled data for M4.

**Part 2: the recall model and the cloud**

- **A recall model.** Six model families (constant, per-memory rate, logistic regression, LightGBM, MLP, half-life regression written out in numpy), one feature function shared by training and serving (`reminisce_common/features.py`), split by family. Selected in M3: logistic regression; the M4 rerun on v3 data selected an MLP. See [The recall model](../../README.md#the-recall-model).
- **Experiments in Weights & Biases.** E1–E5 (model family, features, tuning sweeps, wrong forgetting assumptions, data size). Results: [`docs/examples/experiments.md`](../examples/experiments.md).
- **A session simulator** (`src/session-simulator`): simulated people built from the hidden ground truth (three forgetting rules, decline, day-to-day noise, a spacing effect, hint benefits). It is the only code that reads ground truth; the trainer's `simulate` and `policy` steps call it.
- **An evaluation framework** that scores one session (a report card) and scores overall (model quality; adaptive vs. fixed-hint vs. random policy on the same simulated people, with bootstrap CIs and a weighting sensitivity check). [`docs/evaluation_plan.md`](../evaluation_plan.md).
- **Adaptive sessions.** `recall-service` (`src/model-deploy`) serves the model; the API adds `GET /families/{id}/adaptive/next-cue`, `GET /families/{id}/recall-predictions` and `kind: "adaptive"` sessions, and falls back to the baseline if recall-service is down. The Session tab has a baseline/adaptive switch. [`docs/api.md`](../api.md).
- **The pre-registered adaptive policy lost**, and selection only became the default post hoc. See [Policy results](#policy-results).
- **Vertex AI.** A custom training job (`make train-vertex`) and a pipeline `simulate → featurize → train → evaluate → register` (`src/ml-workflow`, `make pipeline-run`), which promotes a model to the W&B `production` alias only if it passes the evaluation gate. The same steps run locally with no credentials (`make pipeline-local`).
- **Google Cloud deployment.** Four Cloud Run services, three Cloud Run jobs, Cloud SQL (Postgres 17 + pgvector), synthetic data mounted from GCS, secrets in Secret Manager. [`docs/deployment.md`](../deployment.md).
- **Monitoring.** Cloud-Logging-native JSON logs, request logs, four log-based metrics (errors, prediction latency, predicted-p distribution, fallbacks), a dashboard and a 5xx alert. [`docs/monitoring.md`](../monitoring.md).
- **Real data ingested with real models.** 10 participants, 50 memories with photo, description and voice (`data-v3`); aggregates in [`docs/examples/pilot_summary.md`](../examples/pilot_summary.md). Not deployed to the cloud.
- Results for the presentation on one page: [`docs/history/m3_results.md`](m3_results.md).

## What Milestone 2 shipped

The memory graph and its RAG pipeline: the data-collector validates data and enforces consent; the data-processor transcribes voice notes, describes photos (scene only), extracts one event per upload, assigns provenance in code, resolves people, links duplicate events and flags conflicts, then embeds one chunk per memory into pgvector; the api-service retrieves within one family. The details moved to [`docs/architecture.md`](../architecture.md):

- [The RAG pipeline in eleven steps](../architecture.md#the-rag-pipeline-in-eleven-steps), with the `make demo` retrieval example.
- [Reproducible ingestion](../architecture.md#reproducible-ingestion): why `make repro-check` passes.
- [Schema overview](../architecture.md#schema-overview) of `db/init.sql`.
- [Design decisions (Milestone 2)](../architecture.md#design-decisions-milestone-2) and [credentials and security](../architecture.md#credentials-and-security).


### Milestone 2 requirements and where to find them

| Requirement | Where |
|---|---|
| Python containers, each with uv `pyproject.toml` + `uv.lock` | `src/{data-collector,data-processor,api-service,synthetic-generator}/` (`Dockerfile`, `pyproject.toml`, `uv.lock`) |
| One-command pipeline | `make run` (`docker-compose.yml`) |
| Data versioning | DVC (`data/raw/real.dvc`, `data/cache/real.dvc`, `data/{synthetic,ground_truth,cache}/generated.dvc`; tag `data-v2.1`), [`docs/data_versioning.md`](../data_versioning.md) |
| RAG: collection → chunking → embedding → vector DB | collector → processor `steps/` → `memory_chunks` (pgvector) |
| Retrieval example, input → output | [`docs/examples/retrieval_example.json`](../examples/retrieval_example.json) |
| Sample input → output artifact | [`docs/examples/sample_ingestion/`](../examples/sample_ingestion/) |
| Pipeline logs | [`docs/examples/logs/`](../examples/logs/) (JSON lines from a full run); live logs in `logs/<service>.jsonl` |
| Mock-up + working app skeleton | [`docs/mockups/`](../mockups/), `src/frontend` ↔ `src/api-service` |
| Running instances | [`docs/screenshots/`](../screenshots/) |
| Tests + CI | `make test` (150 tests at M2, 88–97% line coverage per service; 257 tests across 9 services at the end of M3), `.github/workflows/ci.yml` |

### Milestone 1 feedback addressed

- Broader framing: brain health across the cognitive spectrum, with healthy users as the baseline and first real data. Dementia remains the motivation.
- Explicit evaluation, with targets and dataset sizes: [`docs/evaluation_plan.md`](../evaluation_plan.md).
- TF guidance:
  - photos and voice only (no video);
  - voice features from word timestamps;
  - a high / medium / low resonance rating recorded on every baseline attempt;
  - 9 distinct synthetic voices in the seed set;
  - model names and owners in the diagram, and pre- vs post-processing explained in [`docs/architecture.md`](../architecture.md#pre-processing-processing-post-processing).

## Limits at the end of Milestone 3

**Limits now.**

- The recall model is trained and evaluated on simulated people only. Its test AUC (0.633) is below the simulator's own ceiling (0.725).
- The adaptive default (selection only) was chosen post hoc, and its gain is not distinguishable from zero for power-law families or healthy-baseline people.
- The pilot has no recall attempts yet, so nothing real checks the simulator.
- The app has no login yet; that is why the cloud holds only synthetic data and uploads are off.

**Next steps (Milestones 4 and 5).**

- Milestone 4 (frontend): remote collection through the deployed app (participants upload their own photos and voice notes, with the same consent questions and metadata stripping on the server); a family verification flow for unverified facts and duplicate candidates; the adaptive session as the main screen.
- The pilot follow-up session ([`docs/collection/followup_session.md`](../collection/followup_session.md)): the first real recall attempts, as a check on the simulator and the model.
- Confirm the post-hoc default (selection only, start at the open prompt) on fresh simulated people and on the pilot follow-up sessions, and decide whether a score that also rewards fewer failed attempts should bring back hint starts ([`docs/history/m3_results.md`](m3_results.md)).
- Model migration (done in M4, see [`docs/history/decisions_m4.md`](decisions_m4.md)): `gpt-5-mini-2025-08-07` shuts down on December 11, 2026. Move the processor's photo description and extraction (`VLM_MODEL`, `EXTRACTION_MODEL`) to a supported model, then re-warm the recorded-response cache (`make warm-cache`).
- Privacy: local `faster-whisper` so real voice notes never leave our infrastructure.
- Linking in three bands (M4): auto-link when certain, ask the family in the middle band, keep separate below it.
- Milestone 5: drift monitoring against the training distribution, Kubernetes with manual scaling, CI/CD on merge to `main`, and retraining gated on the same evaluation rule.
