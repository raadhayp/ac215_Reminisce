# Milestone 3 progress log

## Final summary (read this first)

**Status: both jobs done.** Branch `milestone3` is pushed and CI is green; `make test` (9 services, 255
tests) and `make lint` pass locally.

**Job 1, pilot data:**
- 10 people and 50 memories, each with photo, description and voice clip, are in DVC with tag
  `data-v3`.
- Ingested with real models: 100 of 100 media items processed, 0 failed. The responses are
  recorded in `data/cache/real`.
- `.env` is back to `MOCK_MODELS=true` and no longer has `OPENAI_API_KEY`.
- **Check by hand:** `~/reminisce-pilot-review/review.md`. Two items are marked "check first":
  - pilot-10: photo 5 matched none of the descriptions (confidence 0.14).
  - pilot-07: photos 3 and 5 were re-paired, because they are swapped relative to the
    description numbers.

**Job 2, Milestone 3:**
- **Experiments:** 73 W&B runs (E1–E5, including the 41 E3 sweep runs) plus the final test run, in
  https://forge.coreweave.com/wandb/raadhaypatel-work/reminisce-recall
- **Selected model:** logistic regression. Test AUC 0.633, ECE 0.041.
- **Pipeline:** the Vertex pipeline promoted `recall-logistic:v18` to `production`; Cloud Run serves it, and `GET /model` reports alias `production`, version `v18`.
- **Cloud Run:**
  - app: https://frontend-xrfclq4icq-ue.a.run.app
  - API: https://api-service-xrfclq4icq-ue.a.run.app
  - model: https://recall-service-xrfclq4icq-ue.a.run.app
- **Commands:** `make smoke-cloud`, `make gcp-monitoring`, `make train-vertex`,
  `make pipeline-run`, `make pipeline-local`, `make deploy [STEP=…]`,
  `make cloud-pause` / `make cloud-resume`.

**Final changes (12 November):**
- Selection-only adaptive is the default; see decision 1.
- `make demo-warm` was run: frontend, api-service and recall-service keep one instance each,
  which costs about $1.40/day idle. `make demo-cold` reverts it, and `make deploy` no longer
  resets it.
- The api-service 5xx alert now e-mails the team's gcloud account e-mail (`make gcp-monitoring`).
- Redeployed images `fa7e6af`. `make smoke-cloud` passes: `/model` reports `production` v18,
  and the adaptive next-cue answers `policy: adaptive` with `start_levels: zero`, start hint 0.
- The recall-service image is now 704 MB (was 1.63 GB): it copies the trainer's model code
  instead of installing the trainer. 200 of 200 test predictions and `/model` are identical.

**Spend this session (estimates):**
- OpenAI: about $1.56. That is the pilot ($1.37) plus an accidental $0.19 described below.
- GCP: under $2 so far (Cloud SQL about $0.30 a day, Vertex job and pipeline about $0.40, Cloud
  Run and Artifact Registry pennies).
- Total: under $4, against the $25 limit.

**Decisions to review** (one line each in `docs/decisions_m3.md`):
1. **Adaptive policy (post-hoc default switch).** The pre-registered policy (start hint from p)
   *lost* to the baseline on the session score (−0.291 [−0.300, −0.282]). We traced it to a
   conflict between the hint-start rule and the credit-based score. Selection only (the model
   picks the memory, every cue starts at the open prompt) wins overall, +0.012 [+0.008, +0.015]
   (not for power-law families or healthy-baseline people, where the CI includes 0), and is
   **now the default** in code, `.env.example`, compose and Cloud Run
   (`ADAPTIVE_START_LEVELS=zero`). This was decided after seeing the results and is marked as
   post-hoc in the evaluation plan, the results page, the README and the decisions log.
   `ADAPTIVE_START_LEVELS=spec` keeps the hint-start variant, which cuts failed attempts per
   cue from 0.82 to 0.14.
2. **HLR rejected.** Half-life regression failed the calibration gate (validation ECE 0.099
   for its best tuned run, 0.120 untuned; the gate is 0.05), so
   logistic regression won on the simplicity tie-break against LightGBM and the MLP.
3. **No pilot data in the cloud.** Only synthetic data is deployed. The pilot stays in the
   private bucket.
4. **Public services.** recall-service is public, like the frontend and the API, so the TF can
   curl `/predict`.
5. **Release model in git.** A 4 KB copy of the model is committed in `models/release/recall/`,
   so a fresh clone runs adaptive sessions offline.
6. **Accidental OpenAI spend.** A local pipeline test by the Vertex work stream ran
   `make synth` while `.env` still had `MOCK_MODELS=false` (during the pilot ingest). It spent
   about $0.19 on gpt-5-mini, and its own output was deleted. The pre-existing DVC data is
   unchanged (`dvc status` is clean). `run_local.sh` now forces mock mode.

**What you must do by hand:**
1. Take the screenshots listed in `docs/screenshots/README.md`. The command for each is given
   there: a W&B run, `make smoke-cloud` output, Cloud Run, the Vertex job and pipeline, the
   dashboard, and the Session tab.
2. Look over the pilot review file.
3. Submit the commit hash of `milestone3` on Canvas **before 9:00 PM ET, Nov 12**.
4. After grading, run `make demo-cold`, which scales the services back to zero, and
   `make cloud-pause`, which stops Cloud SQL.
5. Expect a Google e-mail asking you to confirm the alert notification channel
   (the team's gcloud account e-mail).

**Not verified:**
- The Session tab UI was not clicked through in a browser. Its API calls were tested through
  the frontend proxy.


Running log so the team can catch up at any time. Newest entries at the bottom of each section.

## Job 1: pilot data (10 people, 50 memories)

| Step | Status | Notes |
|---|---|---|
| 1. Inspect folders, match photos to descriptions | done | 10 folders, 5 photos + 1 `.txt` + 1 audio each. 190 gpt-5-mini pairing calls; 1 person's photos re-paired (two swapped); 13 of 50 pairs below 0.8, 1 photo matched no description |
| 2. Transcribe and split audio | done | whisper-1 on 72.7 min (no compression needed); gpt-5-mini segmentation, all 10 recordings in written order, cut confidence 0.85-0.98; ffmpeg clips, full recordings kept |
| 3. Review file (outside the repo) | done | `~/reminisce-pilot-review/review.md`: per-person mapping + cut tables, 18 flags at the top (2 marked "check first") |
| 4. Intake + validate | done | 10 families `pilot-01`..`pilot-10`, 50 items, all with voice; `make intake ARGS=validate` -> valid. Protocol difference in `docs/real_data_protocol.md` |
| 5. Publish, DVC push, tag `data-v3` | done | 121 files pushed; `data/raw/real.dvc` committed; annotated tag `data-v3` |
| 6. Ingest with real models, cache, back to mock | done | Estimate $0.77 (< $5). 100/100 media items done, 0 failed, 50 events. `data/cache/real` pushed (151 files) and committed. `.env` now `MOCK_MODELS=true` and has no `OPENAI_API_KEY` (checked) |
| 7. `docs/examples/pilot_summary.md` | done | Aggregates only; retrieval 10/10 at rank 1 |
| 8. `docs/collection/followup_session.md` | done | Photo-first, 4-level ladder, one `recall_attempts` row per cue, interviewer script |
| 9. README, test, lint, push | done | README "Changes since Milestone 2", feedback row and data table updated; `make test` (8 services) and `make lint` pass |

Spend for Job 1: OpenAI about $1.37 (prep $0.59 measured, ingest about $0.77 estimated).

Notes:
- The raw folder sits in the repo root as `reminisce-pilot-raw/`. It is excluded through
  `.git/info/exclude` (local only) and is outside the Docker build context (`src/`), so it
  cannot be committed or baked into an image.
- `.env` had `GCP_REGION=us-east1s` (typo); corrected to `us-east1`.

## Cloud cost estimate (written before creating paid resources)

| Resource | Rate | Expected for this milestone |
|---|---|---|
| Cloud SQL db-f1-micro, Enterprise, 10 GB HDD, no backups | about $0.011/h + $0.09/GB-month | about $0.30/day while running; `make cloud-pause` stops it |
| Cloud Run (4 services, 3 jobs), scale to zero, max 2 instances | per request-second; free tier covers grading traffic | under $1 |
| Artifact Registry | $0.10/GB-month, about 5 GB of images | about $0.50/month |
| Vertex AI custom job + pipeline, CPU only (e2/n1-standard-4) | about $0.20/h per machine + $0.03 per pipeline run | under $2 |
| Cloud Logging / Monitoring | free tier (50 GB logs) | $0 |
| OpenAI (pilot prep $0.59 + pilot ingest about $0.77 estimated) | | about $1.40 |

Session total expected: under $6, against the $25 stop limit.

## Job 2: Milestone 3 build

(Maintained by the Job 2 work stream.)

| Phase | Status | Notes |
|---|---|---|
| 0. Orient | done | Read the brief, schema, API sessions/hints, ground truth (33 simulated people, 275 memories) |
| 1. Local ML core | done | simulator, shared features + policy, HLR + 5 comparators, evaluation framework, tests |
| 2. Experiments E1-E5 | done | 73 online W&B runs + final test run; results in `docs/examples/experiments.md` |
| 3. Serving | done | recall-service, adaptive endpoints, fallback, Session tab; verified locally |
| 4. GCP bootstrap, Cloud SQL, Cloud Run | done | `make smoke-cloud` passes (see summary) |
| 5. Vertex custom job | done | `customJobs/5238705820069265408` succeeded, W&B run online |
| 6. Vertex pipeline | done | `reminisce-recall-20261111232249` succeeded, gate passed, promoted to `production` |
| 7. Monitoring | done | 4 log-based metrics, dashboard, 5xx alert; logs visible in Cloud Logging |
| 8. Docs + `m3_results.md` | done | README "What's new in Milestone 3", deployment, monitoring, api, screenshots list |

Notes:
- `make simulate` -> 33 families x (baseline, random) x 3 seeds x 30 sessions = 5,940 sessions,
  40,626 cues. Data version `sim-61252b2a-da44f9`.
- `make simulate-to-db` was run against the local database: 12 baseline sessions per seed
  family (rows marked `stop_reason = 'simulated'`; re-running replaces only those).
- Feature parity (`make feature-parity`): 24 seed memories, 0 unexpected mismatches; one
  documented case (fam-marsh h08: the processor adds a person named only in the notes text).
- Finding from the dry run: under the session score, the pre-registered start-hint rule makes the
  adaptive policy lose on recall credit (credit is capped at the start level), while it cuts
  failed attempts from 0.81 to 0.15 per cue. An ablation (`adaptive_select`, same memory choice,
  always hint 0) is reported next to it.

- Results (W&B project https://forge.coreweave.com/wandb/raadhaypatel-work/reminisce-recall):
  selected **logistic regression (C = 0.001)**: within 0.005 val log-loss of LightGBM (best)
  and MLP, simpler; HLR and per-memory failed the ECE <= 0.05 gate (HLR ECE ~0.10-0.12: its
  curve forces p -> 1 right after a review, while simulated people plateau below 1). Val AUC
  0.664 vs per-memory 0.621. Test (once): AUC 0.633, log-loss 0.667, ECE 0.041 (simulator
  ceiling AUC 0.725). Connectivity: small gain (logistic val log-loss 0.6269 -> 0.6252).
- Policy (140 family-seed units, held-out families): pre-registered adaptive vs baseline composite
  -0.291 [-0.300, -0.282] (credit capped by the start hint; failed attempts 0.82 -> 0.14);
  selection-only ablation +0.012 [0.008, 0.015], holds under all three weightings, but its
  per-group CI includes 0 for power-law families and healthy-baseline people.
- Selected model saved locally at `models/recall/selected/` (gitignored; meta.json has the
  W&B run). Its W&B artifact `recall-logistic` has alias `candidate`.

### Phase 3: serving (fork B)

| Step | Status | Notes |
|---|---|---|
| recall-service (`src/model-deploy/`) | done | `/health`, `/model`, `/predict`; loads `MODEL_URI` (local or gs://) or the W&B `production` alias; 12 tests (14 now) |
| api-service adaptive endpoints | done | `/adaptive/next-cue`, `/recall-predictions`, `kind: "adaptive"`, baseline fallback; 29 tests (8 new) |
| Cloud-Logging-native logs + request middleware | done | `severity`, `message`, `httpRequest`, trace id; `reminisce_common/http_logging.py` |
| `PUBLIC_DEMO` | done | uploads and duplicate decisions 403; sessions allowed; tested |
| Session tab toggle | done | baseline/adaptive choice, predicted p, start hint, model version |
| docs/api.md, Makefile, CI, compose | done | recall-service in `SERVICES`, CI matrix, compose (`./models` mounted read-only) |
| Local end-to-end check | done | mock mode, full stack: recall-predictions for fam-russo (8 memories), adaptive session start → next-cue (policy adaptive, p 0.60, start hint 1 under the then-default `spec`; now 0) → attempt 201 → next memory → end 200; recall-service stopped → `baseline_fallback` + warning log, `/recall-predictions` 503; via the frontend proxy on :3000 too |

### Vertex (fork C)
- Cost estimate before creating resources: Artifact Registry ~1 GB image ($0.10/GB-month);
  one custom job on e2-standard-4 for ~10 min (~$0.05); one pipeline run, 5 steps on default
  CPU machines (~$0.25 compute + $0.03 run fee); Secret Manager and GCS pennies. Budget: < $1,
  hard cap $5. CPU only, no GPUs.
- Built: one training image (`src/model-training/Dockerfile`), trainer steps `simulate` /
  `evaluate` / `register` (`trainer/pipeline_steps.py`), `vertex/job.yaml` + `make
  train-vertex`, the KFP pipeline in `src/ml-workflow/` (`make pipeline-compile|run|local`),
  `src/deployment/iam_train.sh` (`make train-iam`). Commits 734d92a, a527d01, adc5d99.
- GCP created (all labelled app=reminisce where labels apply): APIs aiplatform,
  artifactregistry, secretmanager, iam, cloudresourcemanager; Artifact Registry repo
  `us-east1-docker.pkg.dev/reminisce-512220/reminisce`; service account `reminisce-train`
  (aiplatform.user, logging.logWriter, bucket objectAdmin + legacyBucketReader on our bucket
  only, secretAccessor on `wandb-api-key` only); secret `wandb-api-key`.
- Data in GCS: `gs://reminisce-dvc-rmz/datasets/sim/sim-61252b2a-da44f9/` (job input),
  `gs://reminisce-dvc-rmz/datasets/sim-inputs/61252b2a/` (pipeline input: family.json files +
  ground truth, no media).
- `make pipeline-local` verified twice: on v2 it reproduces data version `sim-61252b2a-da44f9`,
  val AUC 0.664 vs per-memory 0.621, ECE 0.023 -> `production`; in grader mode (no v2, mock
  template families) it runs offline in ~11 s and registers `candidate` (val ECE 0.060 > 0.05).
- Custom job **SUCCEEDED** (`customJobs/5238705820069265408`, e2-standard-4, image
  `model-training:a527d01`, 31 s of training): W&B run online
  https://forge.coreweave.com/wandb/raadhaypatel-work/reminisce-recall/runs/9woze0uo
  (val AUC 0.664, ECE 0.023; artifact `recall-logistic:v17`, alias `candidate`); model at
  `gs://reminisce-dvc-rmz/training-runs/vertex-20261112-040952/model/`.
- Pipeline run 1 (`reminisce-recall-20261111231038`) FAILED at simulate: Cloud Storage FUSE
  refuses `shutil.copytree`'s metadata copies. Fixed in `trainer/io.py` (699975c).
- Pipeline run 2 (`pipelineJobs/reminisce-recall-20261111232249`) **SUCCEEDED** in 352 s
  (simulate 92 s, featurize 62 s, train 82 s, evaluate 31 s, register 82 s). Gate passed
  (val AUC 0.664 > per-memory 0.621, ECE 0.023 <= 0.05) -> `production`:
  `gs://reminisce-dvc-rmz/models/recall/logistic-sim-61252b2a-da44f9-45xet5bd/`, pointer
  `gs://reminisce-dvc-rmz/models/recall/production.json`, W&B `recall-logistic:v18` alias
  `production`; run https://forge.coreweave.com/wandb/raadhaypatel-work/reminisce-recall/runs/45xet5bd.
- `register` now also writes `registry_version` (dd468a2). The v18 model's meta.json,
  registration.json and production.json in GCS were patched once by hand to add
  `registry_version: "v18"` (files written by run 2; model files unchanged).
- Vertex spend estimate: custom job + 2 pipeline runs ~ $0.15; Artifact Registry ~1-2 GB of
  images ~ $0.20/month. OpenAI (accident above) ~ $0.19.
- Incident: while testing `pipeline-local`, `make synth` sourced `.env` (MOCK_MODELS=false at
  the time, for the pilot ingest) and wrote 24 families with gpt-5-mini (estimate $0.19);
  the media step was stopped by the $1 cost limit before any call. The outputs (inside
  DVC-tracked folders) were deleted. `run_local.sh` now never sources `.env` and forces mock.
- `pipeline-run` submits with the user's ADC: the `.env` key (reminisce-dev) has only storage
  access and was denied `aiplatform.pipelineJobs.create`.

### Job 2 notes for README
- New services: `src/session-simulator` (CLI `simulator`), `src/model-training` (CLI `trainer`).
- New targets: `make simulate`, `make simulate-to-db`, `make feature-parity`, `make train
  [MODEL=...]`, `make experiments [STEPS=...]`, `make experiments-report`.
- Shared code: `reminisce_common/features.py` (train and serve), `reminisce_common/policy.py`
  (evaluator and API), `reminisce_common/names.py` (name resolution, moved from the processor).
- Vertex AI (one-time): `make train-iam` (AR repo, `reminisce-train` SA, `wandb-api-key`
  secret from `.env`, never printed).
- Training job: `make train-vertex` (pushes the image, uploads the simulated dataset if
  missing, creates the custom job from `src/model-training/vertex/job.yaml`; CPU
  e2-standard-4). Follow it: `gcloud ai custom-jobs list --region us-east1` or console
  Vertex AI -> Training -> Custom jobs. Multi-GPU: not applicable (see job.yaml comment).
- Pipeline: `make pipeline-compile` (committed `src/ml-workflow/pipeline.yaml`, checked in
  CI), `make pipeline-run` (Vertex AI -> Pipelines; root `gs://$GCS_BUCKET/pipeline-root`),
  `make pipeline-local` (no GCP, W&B offline; writes `data/simulated/pipeline-local/`).
  Status: `uv run --project src/ml-workflow --frozen python src/ml-workflow/run.py status <name>`.
- Registry: W&B artifact `recall-logistic` aliases `candidate` / `production`
  (https://forge.coreweave.com/wandb/raadhaypatel-work/reminisce-recall, Artifacts tab);
  the model files at `gs://$GCS_BUCKET/models/recall/<version>/` and the pointer
  `gs://$GCS_BUCKET/models/recall/production.json` (`model_uri`) for recall-service's
  MODEL_URI. Optional Vertex Model Registry upload: command in `src/ml-workflow/README.md`.
