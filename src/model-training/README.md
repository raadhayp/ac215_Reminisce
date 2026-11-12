# model-training

The recall model: predicts the probability that a person recalls a memory **unaided** if we
cue it now. Trained on simulated sessions (`src/session-simulator`), tracked in Weights &
Biases (project `reminisce-recall`).

## Layout

| Path | What it is |
|---|---|
| `trainer/models/hlr.py` | Half-life regression in numpy: model, loss and gradient written out |
| `trainer/models/baselines.py` | Constant base rate, per-memory smoothed rate |
| `trainer/models/tabular.py` | Logistic regression, MLP (scikit-learn), LightGBM |
| `trainer/data.py` | Featurize simulated cues (shared `reminisce_common.features`), split by family |
| `trainer/train.py` | One training run: fit, score, save, log to W&B |
| `trainer/evaluate.py` | Session report card, policy comparison, bootstrap CIs, sensitivity |
| `trainer/experiments.py` | E1-E5, the selection rule, the single test evaluation |
| `trainer/report.py` | Writes `docs/examples/experiments.md` from the saved results |
| `trainer/metrics.py` | AUC, log loss, Brier, ECE and the reliability table |
| `trainer/tracking.py` | W&B runs, artifacts and plots (offline without a key) |
| `trainer/io.py` | Local paths and `gs://` URIs read the same way |
| `trainer/pipeline_steps.py` | `simulate`, `evaluate` and `register`: the Vertex AI pipeline's own subcommands |
| `vertex/` | `push_image.sh` (`make train-image`), `train_vertex.sh` + `job.yaml` (`make train-vertex`) |
| `configs/*.yaml` | Training configs (`recall.yaml` is the selected model) |
| `experiments/results/*.json` | Saved results of every experiment (committed) |

Every model family has the same interface: `fit(df, y)`, `predict_proba(df)`, `params()` and
`save(dir)`; `load_model(dir)` reads `meta.json` and returns the right family. The trainer, the evaluator and the serving
code treat them identically.

## Commands

```bash
make simulate                     # simulated sessions -> data/simulated/current/
make train                        # selected model (configs/recall.yaml) -> models/recall/local
make train MODEL=hlr              # any config
make experiments                  # E1-E5, selection, test, policy comparison, report
make experiments STEPS=E1,E2      # only some steps
make experiments-report           # docs/examples/experiments.md from the saved results
```

Directly:

```bash
uv run --project src/model-training --frozen python -m trainer train \
  --data data/simulated/current --config src/model-training/configs/recall.yaml \
  --out models/recall/local       # --data and --out also accept gs:// URIs
```

In its Docker image (the one Vertex AI and the pipeline steps run; entry point `python -m trainer`):

```bash
docker build -f src/model-training/Dockerfile -t reminisce-model-training:local src
docker run --rm -v "$PWD/data/simulated/current:/data:ro" -v "$PWD/models:/models" \
  reminisce-model-training:local train --data /data --config configs/recall.yaml \
  --out /models/recall/local
```

## W&B

Settings come from the environment: `WANDB_API_KEY`, `WANDB_ENTITY`, `WANDB_PROJECT` (default
`reminisce-recall`), `WANDB_BASE_URL` (our server runs on CoreWeave,
`https://api.forge.coreweave.com`) and optionally `WANDB_MODE`. The Makefile loads them from
`.env`. Without a key, runs are logged offline under `./wandb`
(gitignored), so tests, CI and the grader's mock run need no account.

Each run logs its config, the data version ID, the git commit, validation (or test) metrics,
a calibration plot, a feature-weights table, and the saved model as a W&B artifact
(`recall-<family>`). The selected model's final run gets the alias `candidate`.

## Environment variables

| Variable | Use |
|---|---|
| `WANDB_API_KEY`, `WANDB_ENTITY`, `WANDB_PROJECT`, `WANDB_BASE_URL`, `WANDB_MODE` | W&B (above) |
| `WANDB_API_KEY_SECRET` | set by the pipeline: the Secret Manager secret to read the key from |
| `GIT_COMMIT` | code version on each run (set in the image; else the local `git` HEAD) |
| `GCP_PROJECT`, `GCS_BUCKET`, `GCP_REGION`, `AR_REPO` | `vertex/*.sh` (region default `us-east1`, repo `reminisce`) |
| `SIM_DIR` | `train_vertex.sh`: the simulated dataset to upload (default `data/simulated/current`) |

## The model

Half-life regression (Settles & Meeder, 2016): `p = 2^(-delta/h)`, `h = 2^(theta . x)`,
where delta is days since the memory was last cued. The loss and its gradient are in the
docstring of `trainer/models/hlr.py`; a test checks the gradient against finite differences.
Which family we deploy is decided by experiments and the rule in `docs/model_selection.md`.

## Ground truth

Only the session simulator and `trainer/evaluate.py` (through the simulator) read
`data/ground_truth/`. Training uses the simulated outcomes, not the hidden parameters.
`families.parquet` carries each simulated person's forgetting rule and profile, which are used
to split and break down results, never as features.
