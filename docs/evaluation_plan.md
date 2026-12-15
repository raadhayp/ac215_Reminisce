# Evaluation plan

This answers the main Milestone 1 feedback: define evaluation explicitly, with concrete
targets and dataset sizes.

Reminisce makes no clinical claims. The metrics describe how well the system helps someone
reach their own memories in a session, not anyone's health.

## What we compare

| System | How it picks a memory | How it hints |
|---|---|---|
| **Fixed-hint static-RAG baseline** (built in M2: `GET /families/{id}/baseline/next-cue`) | seeded round-robin, no adaptivity | the same 4-level ladder for every memory, from verified facts only |
| **LLM-from-history baseline** (moved to M5; not built) | an LLM reads the session history and chooses | LLM-written hints from verified facts |
| **Adaptive Reminiscence** (M3) | the recall model's predicted unaided-recall probability | starts at the open prompt (hint 0) by default; the pre-registered rule (start level from p) is `ADAPTIVE_START_LEVELS=spec` |

## Metrics

### Session level
- **Unaided recall rate** — share of cues answered with `outcome = unaided` (hint level 0).
- **Mean hints per memory** — average `hint_level` at which the memory was recalled
  (missed = 4).
- **Resonance distribution** — share of high / medium / low ratings (the TF-requested signal),
  overall and per system.
- **Session completion** — share of sessions that end normally rather than on a stop signal.

### Coverage constraint
A system could raise its unaided recall rate by only cueing memories that are easy to
recall. To rule that out, every memory must be cued at least once every 5 sessions, and all
systems are compared on the same memory set. A session that breaks it scores 0 on the composite.

### Memory level (built in M4: `evaluate.per_memory_report`, in `final.json`)
Scored on the test families' held-out cues with the selected model's predictions:
- **Per-memory unaided trajectory:** for each memory in each simulated run, the unaided rate
  over its first third of cues vs its last third, observed and predicted. Reported: the share
  of memories that improve or decline (by more than 0.05), and how well the predicted change
  tracks the observed one (correlation, mean absolute error).
- **Per-memory calibration:** for each memory with at least 10 cues, |mean predicted p −
  observed unaided rate|. Reported: median, 90th percentile, share within 0.10.
- **Recall by life period and by emotional weight:** observed vs predicted unaided rate per
  group.

### Recall model (M3)
- **Discrimination:** AUC for predicting unaided recall on held-out sessions.
- **Calibration:** log-loss and a reliability curve (predicted vs observed unaided recall).
- Compared against two simple predictors: the memory's historical recall rate, and a
  constant base rate.

### Robustness
- All of the above on simulated patients whose forgetting follows **different rules than the
  model assumes** (`data/ground_truth/`: power-law forgetting, and a retrograde gradient where
  recent memories fade first). The third rule is the model's own, `exponential`; one seed
  family pairs it with high day-to-day variability. The simulator supports exactly these three
  rules: `exponential`, `power_law` and `retrograde_gradient`. The system must not win only by
  learning its own simulator.

## Targets

| Metric | Target |
|---|---|
| Unaided recall rate, adaptive vs fixed-hint baseline | **≥ 10 percentage points higher** |
| Unaided recall rate, adaptive vs LLM-from-history baseline | **≥ 5 percentage points higher** (not measured: baseline not built) |
| Mean hints per memory, adaptive vs fixed-hint baseline | **≥ 20 % fewer** |
| Recall model AUC on held-out sessions | **≥ 0.75** |
| Recall model log-loss | **lower than both simple predictors** |
| Targets hold on the mismatched-forgetting simulated patients | at least 2 of the 3 forgetting rules |
| Coverage constraint (every memory cued at least once every 5 sessions, same memory set for all systems) | **met in every compared run** |
| Per-memory calibration (M4) | median gap **≤ 0.10**, 90th percentile **≤ 0.20**, **≥ 60 %** of memories within 0.10 |
| Recall by life period and by emotional weight (M4) | predicted vs observed gap **≤ 0.05** in every group with at least 500 cues |
| Per-memory trajectory (M4) | correlation of predicted with observed change **≥ 0.5**, mean absolute error **≤ 0.15** |

The three per-memory targets were set in Milestone 4 before the v3 results were computed.

**Milestone 4 (v3, selected MLP, test families; [`examples/experiments_v3.md`](examples/experiments_v3.md))
against these targets:**

| Target | Milestone 4 (v3) | Met? |
|---|---|---|
| Unaided rate ≥ 10 points higher (selection-only vs baseline) | 0.599 vs 0.598 | no |
| ≥ 20 % fewer hints | hint cost 0.905 vs 0.915, −0.010 [−0.014, −0.007], about 1 % fewer | no |
| Recall model AUC ≥ 0.75 | test AUC 0.675; the simulator's own probability reaches 0.730 | no (above the ceiling) |
| Log-loss below both simple predictors | validation 0.6330 vs per-memory rate 0.6659 and constant 0.6764 | yes (validation) |
| Coverage kept in every compared run | adaptive and baseline 1.000; random 0.994 | adaptive and baseline: yes |
| Per-memory calibration | median 0.063, 90th percentile 0.135, 76.6 % within 0.10 | yes |
| Recall by life period and emotional weight (≤ 0.05) | every group within 0.014 except recent memories, −0.050 (predicted 0.499 vs observed 0.549) | no (just) |
| Per-memory trajectory | correlation 0.172, MAE 0.189 | no |

Selection-only adaptive beats the baseline by +0.002 [+0.001, +0.003] on the composite (M3:
+0.012 [+0.008, +0.015]); the gain shrank with ten times the people. The pre-registered
hint-start policy loses again (−0.271 [−0.275, −0.267]).

These targets are the smallest gaps we would consider meaningful, and we will revisit them
after the first M3 results.

**Milestone 3 against these targets** (selection-only default vs. the fixed-hint baseline, 140
held-out (family, seed) units; [`examples/experiments.md`](examples/experiments.md)):

| Target | Milestone 3 | Met? |
|---|---|---|
| Unaided rate ≥ 10 points higher | 0.587 vs 0.578, +0.9 points | no |
| ≥ 20 % fewer hints | hint cost 0.954 vs 0.991, −0.037 [−0.051, −0.025], about 4 % fewer | no |
| Recall model AUC ≥ 0.75 | test AUC 0.633. The simulator's own hidden probability reaches only 0.725 on the same cues, so this target is above what this simulator allows | no |
| Log-loss below both simple predictors | validation log-loss 0.6247, vs per-memory rate 0.6536 and constant 0.6621 | yes (validation) |
| Unaided rate ≥ 5 points above the LLM baseline | the LLM baseline was not built | not measured; moved to M5 |
| Targets hold on 2 of 3 forgetting rules | the main targets were not met overall | no |
| Coverage kept in every compared run | kept in every adaptive and baseline unit; the random policy broke it in some sessions (coverage kept 0.988), which score 0 | adaptive and baseline: yes |

The pre-registered adaptive policy (start hint from p) moved away from both session targets:
unaided rate 0.002 and hint cost 2.15 ([below](#result-the-pre-registered-policy-lost-and-what-we-changed)).

The deploy gate (`trainer register`, the pipeline's last step) has three conditions: beat the
per-memory rate on validation AUC and have validation ECE ≤ 0.05 (the selection rule's, since
Milestone 3), and beat the current production model's validation log-loss on the same rows
(Milestone 4: the evaluate step re-scores production on the run's own validation families). A
model that fails any of them is registered as `candidate`, not `production`. From Milestone 5,
`.github/workflows/retrain.yml` runs the pipeline when the model's code or its data changes on
`main`, so the gate is applied automatically, and the redeploy only starts when production
changed (see [`model_selection.md`](model_selection.md#the-deploy-gate)). The targets above are
what we report against, not the gate.

One known weakness remains for future work: the split hashes and sorts families, so adding
data moves the cut points and a family can change split between data versions; a fixed hash
threshold per split would keep each family's split.

## Dataset sizes

| Data | Size | Status |
|---|---|---|
| Seed families (hand-built) | 3 families, 14 family-supplied people, 24 memories (25 uploads, 12 voice notes) | done (M2) |
| Generated synthetic dataset v2 | 30 families, 112 people, 251 memories, 260 photos, 84 voice notes, labeled hard cases (`docs/synthetic_data.md`) | done (M3) |
| Real memories from the team (pilot) | 2 families (team-raadhay, team-zani), 11 memories, 11 photos, 20 people, with consent, collected with `docs/real_data_protocol.md` | done (M2) |
| Real pilot batch (`data-v3`) | 10 participants, 50 memories, 50 photos, 50 voice clips (67 min), consented, ingested with real models | done (M3) |
| Simulated sessions | 33 simulated people (3 seed + 30 generated) × 2 policies × 3 seeds × 30 sessions = 5,940 sessions, 40,626 cues (`sim-61252b2a-da44f9`) | done (M3) |
| Generated synthetic dataset v3 | 299 families (300 planned), text only (placeholder media), three writer providers, a persona per uploader (`docs/synthetic_data.md`) | done (M4, `data-v5`) |
| Simulated sessions, M4 | 332 simulated people (3 seed + 30 v2 + 299 v3), 59,760 sessions, 403,264 cues (`sim-8567dcad-4da811`) | done (M4) |
| Recall-model method check | Duolingo half-life regression dataset (public) | moved to M5 (below) |

## Moved to Milestone 5

Neither item was built in Milestone 5, which went to deployment (GKE), accounts and automated
retraining; both remain future work, with the designs below.

- **LLM-from-history baseline:** moved to M5 because Milestone 4 focuses on the frontend and
  testing. Planned design: an LLM reads a session's history text and picks the next memory
  and hint level from verified facts, run on a subset (about 14 families × 2 seeds × 10
  sessions) inside a cost cap, with recorded responses for replay.
- **Duolingo method check:** moved to M5 for the same reason. Planned design: fit our HLR and
  logistic models on a public sample of the Duolingo half-life regression data (licence and
  URL checked first) and compare with the published HLR numbers, to check our HLR
  implementation on real forgetting data.

## Milestone 3: the scoring framework

Implemented in `src/model-training/trainer/evaluate.py`; results in
[`examples/experiments.md`](examples/experiments.md).

### Scoring one session (a report card)

Each component is reported on its own; the composite is only a summary.

| Component | Definition |
|---|---|
| Recall credit | Per cue: unaided 1.0, recalled at hint 1 = 0.67, hint 2 = 0.33, hint 3 = 0.1, missed or incorrect 0. Session score = mean credit |
| Hint cost | Mean hint level needed (missed or incorrect = 4) |
| Resonance | Share of high / medium / low |
| Effort | Median response latency |
| Failed attempts | Mean hint levels tried without success before the cue ended (reported, not in the composite) |
| Coverage | Every memory cued at least once in the last 5 sessions (checked from the 5th session) |
| Composite (proposed) | 0.6 × recall credit + 0.2 × high-resonance share + 0.2 × (1 − hint cost / 4); **0 if coverage is broken** |

Why these weights (proposed, not validated): recall is the purpose of a session, so it carries
most of the weight; resonance is the TF-requested engagement signal; hint cost is partly
already inside recall credit, so it gets a small separate weight. We check that conclusions
hold under two other weightings, 0.4 / 0.3 / 0.3 and 0.8 / 0.1 / 0.1 (the sensitivity table
in `examples/experiments.md`).

### Scoring overall

- **Model quality:** AUC, log-loss, Brier, expected calibration error and a reliability curve
  on held-out families, against a constant and a per-memory-rate predictor, and against the
  simulator's own hidden probability (the ceiling).
- **Policy quality:** adaptive vs. fixed-hint baseline vs. random on the *same* simulated
  people and seeds (validation + test families, never seen in training). Per (family, seed)
  unit we average the session report cards, take paired differences between policies, and
  give a bootstrap 95% CI. Broken down by forgetting rule and by profile.
- **Trajectory:** session composite over 30 sessions, per profile
  (`examples/figures/trajectory.png`).

### Result: the pre-registered policy lost, and what we changed

The adaptive policy we wrote down before running anything picks the memory with the model,
then **starts the hint ladder from p** (≥ 0.7 → 0, 0.5–0.7 → 1, 0.3–0.5 → 2, < 0.3 → 3). It
**lost to the fixed-hint baseline**: composite −0.291 [−0.300, −0.282] on the same 140 simulated
(family, seed) units. It loses under all three weightings, for every forgetting rule and for
every profile.

We traced it to a conflict between the hint-start rule and the credit-based score. Recall
credit is capped by the level a cue starts at: a cue that starts at hint 2 can earn at most
0.33, even if the person would have recalled it unaided. The model rarely predicts p ≥ 0.7, so
almost every cue started with a hint, and the unaided rate fell to 0.2%.

**Selection only** (the model picks the memory; every cue starts at the open prompt) **wins**:
+0.012 [+0.008, +0.015] on the composite, also under all three weightings. It does not win in
every group: for power-law families (+0.005 [−0.001, +0.011]) and healthy-baseline people
(−0.001 [−0.006, +0.003]) the CI includes 0; the gain comes from the decline profiles and the
exponential and retrograde-gradient rules (per-group numbers in
[`m3_results.md`](history/m3_results.md), from `policy.json`). It is now the default
(`ADAPTIVE_START_LEVELS=zero`) locally and on Cloud Run. **This switch is a post-hoc decision**:
it was made after seeing the comparison, so the +0.012 is not a pre-registered result and needs
confirming on fresh simulated people or real sessions.

The hint-start variant stays available (`ADAPTIVE_START_LEVELS=spec`) because it does something
the composite does not reward: it cuts failed attempts per cue from 0.82 to 0.14, which may
matter more for people who find a run of failures discouraging.

### Limits

- Simulated people are not real people. The simulator encodes our assumptions (forgetting
  rules, the spacing effect, how hints help); the policy comparison measures behaviour under
  those assumptions. Ground truth uses three forgetting rules so the model cannot win only by
  matching one.
- (family, seed) units from the same family are not independent, so the CIs are somewhat
  narrower than a family-level bootstrap would give.
- Real pilot sessions are a sanity check, not evidence: the pilot so far is one recording
  session per person with no recall attempts, and the follow-up session
  (`collection/followup_session.md`) is what first produces real recall attempts.

## Ingestion-quality checks (M2, already measurable)

- Every verified fact is backed by family text (enforced by code + a DB constraint; unit-tested).
- Conflict case and name-variant case are detected (integration-tested).
- Retrieval: for each family, a natural-language query about a known memory returns it first
  (`docs/examples/retrieval_example.json`: 3 / 3).
- Event linking: one true duplicate linked, zero false links across 36 uploads (25 synthetic +
  11 real), in both mock and real-model runs (see `docs/architecture.md`).
