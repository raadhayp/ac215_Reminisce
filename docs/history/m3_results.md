# Milestone 3 results (one page for the slides)

Numbers and figures for the presentation, grouped by its four cornerstones. Sources are
linked; nothing here is computed by hand.

## 1. Data pipeline

| Dataset | Families | Memories | Where | Version |
|---|---|---|---|---|
| Synthetic seed set | 3 | 24 | git (test fixtures) | `syn-…` part of the data version ID |
| Synthetic generated `v2` | 30 | 251 | DVC → GCS | tag `data-v2` |
| Real: team pilot | 2 | 11 | DVC → GCS (private) | tag `data-v2.1` |
| Real: pilot batch, 10 people | 10 | 50 (50 photos, 50 voice clips, 67 min of speech) | DVC → GCS (private) | tag **`data-v3`** |

- **Pilot batch** ([`examples/pilot_summary.md`](../examples/pilot_summary.md)): all 10 consented
  to storage and external models; 100 of 100 media items processed with real models, 0
  failures; local retrieval check 10 of 10 at rank 1; total model cost about $1.37. Real data
  stays out of the cloud deployment.
- **Generated data validation** (Milestone 3 part 1): 11 automatic checks per family, report
  in [`examples/synthetic_report_v2.md`](../examples/synthetic_report_v2.md).
- **Simulated sessions for the recall model**: data version `sim-61252b2a-da44f9`, 33 families
  (3 seed + 30 generated, each with hidden ground truth), 5,940 sessions, 40,626 cues. Split by
  family 60/20/20.

## 2. Modelling experiments

All runs are in W&B, project
[`raadhaypatel-work/reminisce-recall`](https://forge.coreweave.com/wandb/raadhaypatel-work/reminisce-recall)
(73 experiment runs in E1–E5, 41 of them the E3 sweeps, plus the final test run). Full tables:
[`examples/experiments.md`](../examples/experiments.md).

**E1, which model family** (validation, default settings):

| | AUC | log-loss | ECE |
|---|---|---|---|
| constant | 0.500 | 0.662 | 0.004 |
| per-memory rate | 0.621 | 0.654 | 0.063 |
| logistic regression | 0.665 | 0.625 | 0.023 |
| LightGBM | 0.651 | 0.628 | 0.019 |
| MLP | 0.666 | 0.623 | 0.023 |
| half-life regression | 0.648 | 0.701 | 0.120 |

**E2, which features matter** (logistic, validation log-loss): counts only 0.634 → + memory
features 0.627 → + graph connectivity 0.625 → + last hint level 0.625. Connectivity (the TF's
question) helps a little: 0.6269 → 0.6252.

**E3, tuning** (41 grid-sweep runs), best per family on validation log-loss: LightGBM 0.6204,
MLP 0.6226, logistic 0.6247, HLR 0.6878.

**E4, wrong assumptions** (train on exponential-forgetting families only): logistic keeps its
calibration on power-law families (ECE 0.013) and loses some on retrograde-gradient ones
(0.061); HLR is miscalibrated everywhere (ECE 0.09–0.15).

**E5, more data** (logistic, validation AUC): 25% of training families 0.637 → 50% 0.660 →
100% 0.664. Gains flatten after half the families.

**Selection rule** (written in [`model_selection.md`](../model_selection.md) before E1–E3 ran):
lowest validation log-loss among each family's best tuned run; ECE at most 0.05; within 0.005,
the simpler model wins (HLR < logistic < MLP < LightGBM); the winner must beat the per-memory
rate on AUC.

**Chosen: logistic regression (C = 0.001).** LightGBM had the lowest log-loss, but logistic is
within 0.005 of it and simpler. HLR failed the calibration gate: its curve predicts near-certain
recall right after a review, while simulated people level off below 1. It beats the per-memory
rate on validation AUC (0.664 vs 0.621).

**Test set, scored once:** AUC 0.633, log-loss 0.667, ECE 0.041 (8,612 cues). The simulator's own
hidden probability scores AUC 0.725 on the same cues, so that is the most any model could reach.

![Reliability on test](../examples/figures/calibration_test.png)

## 3. Evaluation

**Scoring one session** ([`evaluation_plan.md`](../evaluation_plan.md#scoring-one-session-a-report-card)).
Example: simulated `fam-okafor`, baseline policy, seed 1, session index 10 (the 11th session),
from `data/simulated/current` (`sim-61252b2a-da44f9`), scored with
`trainer.evaluate.session_report`:

| Cue | Hint level reached | Outcome | Resonance | Latency |
|---|---|---|---|---|
| 1 | 0 | unaided | high | 5.3 s |
| 2 | 1 | hinted | medium | 9.9 s |
| 3 | 3 | missed | low | 18.0 s |
| 4 | 1 | hinted | medium | 6.4 s |
| 5 | 0 | unaided | high | 3.5 s |
| 6 | 0 | unaided | high | 10.9 s |
| 7 | 2 | hinted | medium | 10.5 s |

Report card: recall credit 0.667, hint cost 1.14, unaided 43%, resonance high/medium/low
43/43/14%, median latency 9.9 s, coverage kept, **composite 0.629** (0.610 and 0.648 under the
two alternative weightings).

**Scoring overall: policies on the same simulated people and seeds** (14 held-out families × 10
seeds = 140 units, 30 sessions each; paired difference vs. the fixed-hint baseline, bootstrap
95% CI):

| Policy | Composite | Unaided rate | Hint cost | Failed attempts per cue | Δ composite vs baseline |
|---|---|---|---|---|---|
| Fixed-hint baseline (M2) | 0.665 | 0.578 | 0.99 | 0.82 | — |
| Random | 0.657 | 0.577 | 0.99 | 0.81 | −0.008 [−0.011, −0.004] |
| Adaptive, pre-registered (start hint from p) | 0.374 | 0.002 | 2.15 | 0.14 | **−0.291 [−0.300, −0.282]** |
| Adaptive, selection only (start at hint 0); **now the default** | 0.676 | 0.587 | 0.95 | 0.79 | **+0.012 [+0.008, +0.015]** |

- **The pre-registered policy lost** (−0.291). We traced it to a conflict between the
  hint-start rule and the credit-based score: starting a cue at a hint caps the credit it can
  earn, and the model rarely predicts p ≥ 0.7, so almost every cue started with a hint.
- **Selection only wins overall** (+0.012 [+0.008, +0.015]) and is **now the default**
  (`ADAPTIVE_START_LEVELS=zero`, locally and on Cloud Run). This switch is a **post-hoc
  decision**, made after seeing the comparison, so the gain still needs confirming on fresh data.
- The hint-start variant stays available (`ADAPTIVE_START_LEVELS=spec`): it cuts failed attempts
  per cue from 0.82 to 0.14, which the composite does not reward.
- The pre-registered policy loses under all three weightings and in every forgetting rule and
  every profile.
- Selection only wins overall and under all three weightings (sensitivity table in
  [`examples/experiments.md`](../examples/experiments.md)), but not in every group. Per group
  (composite difference vs. baseline, 95% CI, from
  [`policy.json`](../../src/model-training/experiments/results/policy.json)):

  | Group | Δ composite |
  |---|---|
  | exponential forgetting | +0.011 [+0.006, +0.016] |
  | power-law forgetting | +0.005 [−0.001, +0.011] (CI includes 0) |
  | retrograde-gradient forgetting | +0.019 [+0.013, +0.026] |
  | healthy-baseline profile | −0.001 [−0.006, +0.003] (CI includes 0) |
  | mild-decline profile | +0.018 [+0.012, +0.023] |
  | moderate-decline profile | +0.020 [+0.014, +0.026] |

  So the gain comes from the decline profiles and the exponential and retrograde-gradient rules.
  For power-law families and healthy-baseline people we cannot tell selection only from the
  baseline.

![Session score over sessions, per profile](../examples/figures/trajectory.png)

**Limits.** Simulated people are not real people: the comparison measures behaviour under our
simulator's assumptions (three forgetting rules, a spacing effect, hint benefits). (family,
seed) units from one family are not independent, so CIs are somewhat narrow. The 10-person
pilot has no recall attempts yet; the follow-up session
([`collection/followup_session.md`](../collection/followup_session.md)) produces the first real
ones, as a sanity check rather than evidence.

## 4. Cloud

The Milestone 3 deployment. These Cloud Run URLs have not been public since December 15, 2026; the
live app is on GKE ([`deployment.md`](../deployment.md)).

| What | Where / result |
|---|---|
| App (frontend) | https://frontend-xrfclq4icq-ue.a.run.app |
| API (OpenAPI at `/docs`) | https://api-service-xrfclq4icq-ue.a.run.app |
| recall-service | https://recall-service-xrfclq4icq-ue.a.run.app (`/model` shows the production model and its W&B run) |
| Cloud ingestion | Cloud Run Jobs: collector registered 33 synthetic families, processor batch 285 uploads, 0 failed |
| Database | Cloud SQL Postgres 17 + pgvector, `db-f1-micro` |
| Vertex AI custom job | `customJobs/5238705820069265408`, succeeded; W&B run [9woze0uo](https://forge.coreweave.com/wandb/raadhaypatel-work/reminisce-recall/runs/9woze0uo) |
| Vertex AI pipeline | `reminisce-recall-20261111232249`, succeeded: simulate → featurize → train → evaluate → register. Gate passed (val AUC 0.664 vs per-memory 0.621, ECE 0.023), promoted to `production` |
| Model registry | W&B artifact `recall-logistic:v18`, alias `production`; files at `gs://reminisce-dvc-rmz/models/recall/logistic-sim-61252b2a-da44f9-45xet5bd/` |
| Vertex AI Model Registry | Same model (`recall-logistic:v18`, W&B run `45xet5bd`) uploaded as `reminisce-recall`, model ID `6039206154024779776`, version 1, pointing at the folder above. Stored only: recall-service serves it, no Vertex endpoint is deployed |
| W&B project | https://forge.coreweave.com/wandb/raadhaypatel-work/reminisce-recall |
| Monitoring | Dashboard "Reminisce (M3)" (7 charts), 4 log-based metrics, 1 alert on api-service 5xx ([`monitoring.md`](../monitoring.md)) |
| Smoke test | `make smoke-cloud`: `/health`, `/model`, `/predict` (p = 0.565 on the example row) and the adaptive next-cue (`policy: adaptive`) all answer |

Only synthetic data is in the cloud; the pilot stays in the private bucket via DVC.

## What's next

- **Milestone 4 (frontend):** remote collection through the deployed app (participants upload
  their own photos and voice notes with the same consent and metadata stripping on the server),
  a family verification flow for unverified facts and duplicate candidates, and the
  adaptive session as the main screen.
- **Milestone 5:** the pilot follow-up session as real recall data; drift monitoring against the
  training distribution; a performance-gated retraining job that promotes a new model only if
  it passes the same evaluation gate.
