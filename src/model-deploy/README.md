# model-deploy: recall-service

This folder builds the `recall-service` image (the name used in compose, Cloud Run and the logs).

Serves the selected recall model. api-service calls it to get, for every memory of a family,
the probability that the person recalls it unaided right now. The adaptive policy uses that.

| Endpoint | What it returns |
|---|---|
| `GET /health` | 200 and the served model version (the model loads before traffic is accepted) |
| `GET /model` | model version, family, features, data version, git commit, W&B run URL, registry alias/version, training metrics |
| `POST /predict` | `{"features": {...}}` → `{p, half_life_days, model_version}`; `{"instances": [{...}, ...]}` → `{predictions: [...], model_version}` |

Examples with curl are in [`docs/api.md`](../../docs/api.md).

## Which model it serves

1. `MODEL_URI` if set: a model directory, local (`/models/release/recall` by default in docker
   compose, which mounts `./models` read-only) or `gs://<bucket>/models/recall/<version>/` on
   Cloud Run.
2. Otherwise the W&B Model Registry: artifact `RECALL_ARTIFACT` at alias `RECALL_MODEL_ALIAS`
   (default `production`) in `WANDB_ENTITY`/`WANDB_PROJECT`.

The directory is exactly what the trainer saves, and loading goes through the trainer's own
`load_model`, so any model family the trainer can train can be served.

## Inputs

Each row needs every name in the model's feature list (`GET /model` → `required_inputs`) plus
`delta_days`. api-service builds rows with `reminisce_common.features.build_features`, the same
function training used, so there is no train/serve skew. Missing names, non-numbers or a
negative `delta_days` return 422 with the reason. `log_delta_days` is always computed here as
`log1p(delta_days)`; a value sent by the caller is ignored.

## Logs

One JSON line per request (method, route, status, latency, trace id) and one per prediction
(model version, p, latency). No memory content is ever sent to or logged by this service: only
numbers.

## Run alone

```bash
docker compose up recall-service   # http://localhost:8200/model
```

## Environment variables

| Variable | Use |
|---|---|
| `RECALL_PORT` | HTTP port (container start command; required) |
| `MODEL_URI` | model directory or `gs://` URI; empty = the W&B registry |
| `RECALL_ARTIFACT`, `RECALL_MODEL_ALIAS` | W&B registry artifact and alias (default `recall-mlp`, `production`) |
| `WANDB_API_KEY`, `WANDB_ENTITY`, `WANDB_PROJECT`, `WANDB_BASE_URL` | the W&B registry, only when `MODEL_URI` is empty |
| `LOG_DIR`, `LOG_LEVEL`, `GCP_PROJECT` | logs (the project fills the Cloud Trace field) |

## Tests

```bash
cd src/model-deploy && uv run --frozen pytest   # trains tiny models of every family and serves them
```
