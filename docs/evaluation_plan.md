# Evaluation plan

This answers the main Milestone 1 feedback: define evaluation explicitly, with concrete
targets and dataset sizes.

Reminisce makes no clinical claims. The metrics describe how well the system helps someone
reach their own memories in a session, not anyone's health.

## What we compare

| System | How it picks a memory | How it hints |
|---|---|---|
| **Fixed-hint static-RAG baseline** (built in M2: `GET /families/{id}/baseline/next-cue`) | seeded round-robin, no adaptivity | the same 4-level ladder for every memory, from verified facts only |
| **LLM-from-history baseline** (M3) | an LLM reads the session history and chooses | LLM-written hints from verified facts |
| **Adaptive Reminiscence** (M3) | the recall model's predicted unaided-recall probability | hint level chosen from predicted recall |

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
systems are compared on the same memory set. A run that breaks this does not count.

### Memory level
- Per-memory trajectories across sessions: outcome and hint level over time, by life period
  and emotional weight (`recall_attempts` joined to `memory_events`).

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
| Unaided recall rate, adaptive vs LLM-from-history baseline | **≥ 5 percentage points higher** |
| Mean hints per memory, adaptive vs fixed-hint baseline | **≥ 20 % fewer** |
| Recall model AUC on held-out sessions | **≥ 0.75** |
| Recall model log-loss | **lower than both simple predictors** |
| Targets hold on the mismatched-forgetting simulated patients | at least 2 of the 3 forgetting rules |
| Coverage constraint (every memory cued at least once every 5 sessions, same memory set for all systems) | **met in every compared run** |

These targets are the smallest gaps we would consider meaningful, and we will revisit them
after the first M3 results.

The AUC and log-loss targets become the **Milestone 5 deploy gate**: an automatically
retrained model is only promoted if it meets them.

## Dataset sizes

| Data | Size | Status |
|---|---|---|
| Seed families (hand-built) | 3 families, 14 family-supplied people, 24 memories (25 uploads, 12 voice notes) | done (M2) |
| Generated synthetic dataset v2 | 30 families, 112 people, 251 memories, 260 photos, 84 voice notes, labeled hard cases (`docs/synthetic_data.md`) | done (M3) |
| Real memories from the team (pilot) | 2 families (team-raadhay, team-zani), 11 memories, 11 photos, 20 people, with consent, collected with `docs/real_data_protocol.md` | done (M2); more friends in M3 |
| Simulated patients | ≈ 12 simulated patients × 20 sessions (≈ 240 sessions, ≈ 1,200–2,400 recall attempts (5–10 memories per session)) | M3 |
| Recall-model method check | Duolingo half-life regression dataset (public) | M3 |

## Ingestion-quality checks (M2, already measurable)

- Every verified fact is backed by family text (enforced by code + a DB constraint; unit-tested).
- Conflict case and name-variant case are detected (integration-tested).
- Retrieval: for each family, a natural-language query about a known memory returns it first
  (`docs/examples/retrieval_example.json`: 3 / 3).
- Event linking: one true duplicate linked, zero false links across 36 uploads (25 synthetic +
  11 real), in both mock and real-model runs (see `docs/architecture.md`).
