# Milestone 3 progress log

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
| Cloud Run (5 services, 3 jobs), scale to zero, max 2 instances | per request-second; free tier covers grading traffic | under $1 |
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
| 3+ | not started | serving, GCP, Vertex, monitoring (main thread) |

Notes:
- `make simulate` -> 33 families x (baseline, random) x 3 seeds x 30 sessions = 5,940 sessions,
  40,626 cues. Data version `sim-61252b2a-da44f9`.
- `make simulate-to-db` was run against the local database: 12 baseline sessions per seed
  family (rows marked `stop_reason = 'simulated'`; re-running replaces only those).
- Feature parity (`make feature-parity`): 24 seed memories, 0 unexpected mismatches; one
  documented case (fam-marsh h08: the processor adds a person named only in the notes text).
- Finding from the dry run: under the session score, the spec's start-hint rule makes the
  adaptive policy lose on recall credit (credit is capped at the start level), while it cuts
  failed attempts from 0.81 to 0.15 per cue. An ablation (`adaptive_select`, same memory choice,
  always hint 0) is reported next to it.

- Results (W&B project https://forge.coreweave.com/wandb/raadhaypatel-work/reminisce-recall):
  selected **logistic regression (C = 0.001)**: within 0.005 val log-loss of LightGBM (best)
  and MLP, simpler; HLR and per-memory failed the ECE <= 0.05 gate (HLR ECE ~0.10-0.12: its
  curve forces p -> 1 right after a review, while simulated people plateau below 1). Val AUC
  0.664 vs per-memory 0.621. Test (once): AUC 0.633, log-loss 0.667, ECE 0.041 (simulator
  ceiling AUC 0.725). Connectivity: small gain (logistic val log-loss 0.6269 -> 0.6252).
- Policy (140 family-seed units, held-out families): spec adaptive vs baseline composite
  -0.29 [CI -0.31, -0.28] (credit capped by the start hint; failed attempts 0.82 -> 0.14);
  selection-only ablation +0.012 [0.008, 0.015], holds under all three weightings.
- Selected model saved locally at `models/recall/selected/` (gitignored; meta.json has the
  W&B run). Its W&B artifact `recall-logistic` has alias `candidate`.

### Phase 3: serving (fork B)

| Step | Status | Notes |
|---|---|---|
| recall-service (`src/model-deploy/`) | done | `/health`, `/model`, `/predict`; loads `MODEL_URI` (local or gs://) or the W&B `production` alias; 12 tests |
| api-service adaptive endpoints | done | `/adaptive/next-cue`, `/recall-predictions`, `kind: "adaptive"`, baseline fallback; 29 tests (8 new) |
| Cloud-Logging-native logs + request middleware | done | `severity`, `message`, `httpRequest`, trace id; `reminisce_common/http_logging.py` |
| `PUBLIC_DEMO` | done | uploads and duplicate decisions 403; sessions allowed; tested |
| Session tab toggle | done | baseline/adaptive choice, predicted p, start hint, model version |
| docs/api.md, Makefile, CI, compose | done | recall-service in `SERVICES`, CI matrix, compose (`./models` mounted read-only) |
| Local end-to-end check | see below | |

### Vertex (fork C)
- Cost estimate before creating resources: Artifact Registry ~1 GB image ($0.10/GB-month);
  one custom job on e2-standard-4 for ~10 min (~$0.05); one pipeline run, 5 steps on default
  CPU machines (~$0.25 compute + $0.03 run fee); Secret Manager and GCS pennies. Budget: < $1,
  hard cap $5. CPU only, no GPUs.

### Job 2 notes for README
- New services: `src/session-simulator` (CLI `simulator`), `src/model-training` (CLI `trainer`).
- New targets: `make simulate`, `make simulate-to-db`, `make feature-parity`, `make train
  [MODEL=...]`, `make experiments [STEPS=...]`, `make experiments-report`.
- Shared code: `reminisce_common/features.py` (train and serve), `reminisce_common/policy.py`
  (evaluator and API), `reminisce_common/names.py` (name resolution, moved from the processor).
