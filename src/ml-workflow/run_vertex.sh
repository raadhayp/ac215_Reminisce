#!/usr/bin/env bash
# Submit one run of the recall pipeline to Vertex AI Pipelines.
#
# 1. push the model-training image (every step runs it)
# 2. upload the simulator inputs: family.json files + hidden ground truth (no media) from data/
#    to gs://$GCS_BUCKET/datasets/sim-inputs/<inputs hash>/, unless already there
# 3. compile with that image and submit (pipeline root and models in our bucket)
set -euo pipefail
: "${GCP_PROJECT:?set GCP_PROJECT}" "${GCS_BUCKET:?set GCS_BUCKET}"
export GCP_PROJECT GCS_BUCKET GCP_REGION="${GCP_REGION:-us-east1}"
export WANDB_ENTITY="${WANDB_ENTITY:-}" WANDB_BASE_URL="${WANDB_BASE_URL:-}"
GENERATED="${GENERATED:-v2,v3}"

HASH="$(uv run --project src/session-simulator --frozen python -c \
  "from pathlib import Path; from simulator.patient import inputs_hash; \
print(inputs_hash(Path('data/synthetic'), Path('data/ground_truth'), '$GENERATED'.split(',')))")"
INPUTS="gs://${GCS_BUCKET}/datasets/sim-inputs/${HASH}"
if ! gcloud storage ls "${INPUTS}/synthetic/" >/dev/null 2>&1; then
  STAGE="$(mktemp -d)"
  rsync -a --include='*/' --include='family.json' --exclude='*' data/synthetic/ "$STAGE/synthetic/"
  rsync -a --include='*/' --include='*.json' --exclude='*' data/ground_truth/ "$STAGE/ground_truth/"
  gcloud storage rsync -r "$STAGE" "$INPUTS" --quiet
fi

export TRAINER_IMAGE="$(bash src/model-training/vertex/push_image.sh | tail -1)"
DATA_TAG="$(git describe --tags --match 'data-v*' --abbrev=0 2>/dev/null || echo none)"
# Submit as the signed-in gcloud user (application-default credentials), like gcloud itself;
# the reminisce-dev key in .env only has storage access. The steps run as reminisce-train.
env -u GOOGLE_APPLICATION_CREDENTIALS \
  uv run --project src/ml-workflow --frozen python src/ml-workflow/run.py submit \
  --inputs-uri "$INPUTS" --models-root "gs://${GCS_BUCKET}/models/recall" \
  --data-version "${DATA_TAG}+inputs-${HASH}" --generated "$GENERATED"
