# ml-workflow

The recall model's training workflow as a Vertex AI Pipeline (KFP v2):

```
simulate -> featurize -> train -> evaluate -> register
```

| Step | Command it runs (model-training image) | Output |
|---|---|---|
| simulate | `trainer simulate --inputs <family.json + ground truth> --out ...` | simulated sessions (parquet) + manifest with the data version |
| featurize | `trainer featurize` | feature rows (shared `reminisce_common.features`) with the family split |
| train | `trainer train --config configs/recall.yaml --alias candidate` | the model; a W&B run with config, data version, metrics, calibration plot, weights, model artifact |
| evaluate | `trainer evaluate` | `evaluation.json`: validation metrics, the per-memory baseline, the gate |
| register | `trainer register --models-root gs://<bucket>/models/recall` | the model under `<version>/`; `production.json` and the W&B alias `production` only if the gate passed, else alias `candidate` with the reason |

The gate is the one in `docs/model_selection.md`: the model must beat the per-memory baseline
on validation AUC and have validation ECE ≤ 0.05.

The pipeline has no ML code of its own. Each step is a container step running one trainer
subcommand (`src/model-training/trainer/pipeline_steps.py`), so `make pipeline-local` runs
the same commands on a laptop. On Vertex, step outputs are paths under `/gcs/<bucket>/...`
(Cloud Storage mounted as a folder), so the trainer only ever reads and writes files.
Only the simulate step reads ground truth.

## Commands

```bash
make pipeline-local    # all five steps locally: no GCP, no key, W&B offline
make pipeline-compile  # writes src/ml-workflow/pipeline.yaml (committed; checked in CI)
make pipeline-run      # pushes the image, uploads the simulator inputs, submits to Vertex AI
```

`pipeline-local` uses the DVC-tracked generated set (v2) if it is present. Without it (no
bucket access), it generates 24 families from templates in mock mode, with no API calls, into
its own output folder (`data/simulated/pipeline-local/`, gitignored).

`pipeline-run` runs as the `reminisce-train` service account (`TRAIN_SA`), with the pipeline root at
`gs://$GCS_BUCKET/pipeline-root`, caching off and the label `app=reminisce`. Check a run with
`uv run --project src/ml-workflow --frozen python src/ml-workflow/run.py status <resource name>`
or in the console: Vertex AI → Pipelines.

## Environment variables

| Variable | Read by | Use |
|---|---|---|
| `TRAINER_IMAGE` | `pipeline.py` (compile time) | image every step runs (default `reminisce-model-training:local`; `pipeline-run` pushes and sets the Artifact Registry tag) |
| `GCP_PROJECT` | `pipeline.py`, `run.py`, `run_vertex.sh` | project; at compile time it also switches the steps from W&B offline to online |
| `WANDB_ENTITY`, `WANDB_BASE_URL`, `WANDB_PROJECT` | `pipeline.py` | W&B settings passed to the steps (online only) |
| `GCS_BUCKET`, `GCP_REGION` | `run.py`, `run_vertex.sh` | pipeline root, inputs and models; region default `us-east1` |
| `TRAIN_SA` | `run.py` | service account the steps run as (default `reminisce-train`) |
| `GENERATED` | `run_vertex.sh` | generated datasets the simulator uses (default `v2,v3`, what production was trained on) |
| `PIPELINE_LOCAL_DIR`, `LOCAL_INPUTS` | `run_local.sh` | output folder (default `data/simulated/pipeline-local`); `mock` forces template inputs |

`make pipeline-compile` unsets `GCP_PROJECT`, `TRAINER_IMAGE`, `WANDB_ENTITY` and
`WANDB_BASE_URL`, so the committed `pipeline.yaml` never depends on your shell.

## Versions

`kfp==2.18.0` and `google-cloud-aiplatform==2.8.0` (latest on PyPI on 2026-11-11).
`google-cloud-pipeline-components` is not used: every step is our own container, and
registration goes to W&B plus our bucket. To also put a model in the Vertex AI Model Registry:

```bash
gcloud ai models upload --region us-east1 --display-name reminisce-recall \
  --artifact-uri gs://$GCS_BUCKET/models/recall/<version> \
  --container-image-uri us-docker.pkg.dev/vertex-ai/prediction/sklearn-cpu.1-5:latest \
  --labels app=reminisce
```

(The artifact is our own format, served by `recall-service`, so Vertex only stores it.)
