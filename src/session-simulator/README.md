# session-simulator

Simulated reminiscence sessions. They are the training data for the recall model and the test
bed for comparing cue policies, until real people have enough sessions of their own.

**Ground-truth rule.** This package and the evaluator in `src/model-training/trainer/evaluate.py` are
the only code that reads `data/ground_truth/`. No service image copies or mounts it, and
nothing in `data-processor`, `api-service` or `recall-service` opens it. The recall model
only sees the simulated *outcomes*, never the hidden parameters that produced them.

## What it simulates

One simulated person per synthetic family, from the family's `family.json` and its hidden
ground-truth file (severity, monthly decline, day-to-day variability, forgetting rule, hint
benefit, per-memory baseline strength).

The probability of unaided recall for a memory (`simulator/recall.py`) combines:
- the memory's baseline strength, lowered by monthly decline × severity;
- the family's forgetting rule applied to the days since the memory was last reviewed:
  exponential, power law, or retrograde gradient (recent memories fade faster);
- day-to-day noise (good and bad days);
- a review effect: a successful recall raises the memory's stability, more when it was
  hard (the spacing effect). This is the lever a good policy can use.

Each hint level adds the family's `hint_benefit_per_level`. A cue starts at the policy's level
and escalates to 3 until recalled or missed. Latency grows as recall gets harder; resonance
follows the memory's emotional weight and how the cue went.

## Fairness

`simulate(patient, policy, n_sessions, seed)` takes the policy as an argument. Every random
draw comes from a stream keyed by (seed, family, ...): the schedule and each day's noise
depend only on (seed, family), and a memory's draws on (seed, family, session, memory). The
baseline, random and adaptive policies therefore face the same days and the same luck.

## Commands

```bash
make simulate        # data/simulated/current/: sessions, attempts, memories, families, manifest
make simulate-to-db  # baseline history for the seed families in local Postgres (after make run)
```

Without make, from the repo root:

```bash
uv run --project src/session-simulator --frozen simulator dataset --out data/simulated/current
#   [--generated v2] [--policies ...] [--seeds ...] [--sessions N]
```

It has no Docker image of its own: it is installed into the model-training image, where the
pipeline's simulate step runs it (`trainer simulate`).

## Environment variables

`dataset` reads none: inputs come from `--synthetic-dir` (default `data/synthetic`) and
`--truth-dir` (default `data/ground_truth`). `to-db` connects with `reminisce_common.config`,
so it needs the `POSTGRES_*` variables and the other required settings; `make simulate-to-db`
loads them from `.env.example` and `.env` and points `POSTGRES_HOST`/`POSTGRES_PORT` at the
host port.

Tests: `uv run --frozen pytest` from this folder, or `make test`. Most tests need nothing
(the recall rules, sessions, the CLI and input checks, on a tiny fake family written to a temp
folder). `tests/test_to_db.py` writes simulated sessions into a throwaway Postgres and checks
they land only for families that were ingested; it skips without a database unless
`REQUIRE_DB=1` (set by `make test` and CI):

```bash
REQUIRE_DB=1 POSTGRES_PORT=5433 uv run --frozen pytest
```

Output columns match the `sessions` and `recall_attempts` tables, plus `start_hint_level`,
`day`, `policy`, `seed` and `true_p` (the true probability, kept for evaluation only and never
used as a feature). `families.parquet` holds each person's forgetting rule and profile, used
only to split and break down results.
