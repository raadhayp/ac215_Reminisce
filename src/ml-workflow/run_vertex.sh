#!/usr/bin/env bash
# Submit one run of the recall pipeline to Vertex AI Pipelines.
#
# 1. push the model-training image (every step runs it)
# 2. upload the simulator inputs: family.json files + hidden ground truth (no media) from data/
#    to gs://$GCS_BUCKET/datasets/sim-inputs/<inputs hash>/, unless already there, and record
#    them as the latest inputs (datasets/sim-inputs/latest.json)
# 3. compile with that image and submit (pipeline root and models in our bucket)
#
# INPUTS=latest skips step 2 and trains on the inputs recorded last (the retrain workflow:
# CI has no DVC data, by design, because the DVC remote also holds the real pilot data).
# UPLOAD_ONLY=1 stops after step 2 (make synth-push and make data-push: new data is uploaded
# and recorded, and pushing its .dvc pointers to main starts the retrain workflow).
# WAIT=1 blocks until the run ends and fails if it failed.
set -euo pipefail
: "${GCP_PROJECT:?set GCP_PROJECT}" "${GCS_BUCKET:?set GCS_BUCKET}"
export GCP_PROJECT GCS_BUCKET GCP_REGION="${GCP_REGION:-us-east1}"
export WANDB_ENTITY="${WANDB_ENTITY:-}" WANDB_BASE_URL="${WANDB_BASE_URL:-}"
GENERATED="${GENERATED:-v2,v3}"
LATEST="gs://${GCS_BUCKET}/datasets/sim-inputs/latest.json"

if [ "${INPUTS:-}" = latest ]; then
  POINTER="$(gcloud storage cat "$LATEST")"
  read_key() { python3 -c "import json,sys; print(json.loads(sys.argv[1])[sys.argv[2]])" "$POINTER" "$1"; }
  INPUTS="$(read_key inputs_uri)"
  DATA_VERSION="$(read_key data_version)"
  GENERATED="$(read_key generated)"
  echo "latest inputs: $INPUTS ($DATA_VERSION)"
else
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
  DATA_TAG="$(git describe --tags --match 'data-v*' --abbrev=0 2>/dev/null || echo none)"
  DATA_VERSION="${DATA_TAG}+inputs-${HASH}"
  printf '{"inputs_uri": "%s", "data_version": "%s", "generated": "%s"}\n' \
    "$INPUTS" "$DATA_VERSION" "$GENERATED" | gcloud storage cp - "$LATEST" --quiet
  echo "latest inputs recorded: $INPUTS ($DATA_VERSION)"
  if [ "${UPLOAD_ONLY:-}" = 1 ]; then exit 0; fi
fi

export TRAINER_IMAGE="$(bash src/model-training/vertex/push_image.sh | tail -1)"
# Submit as the signed-in gcloud user (application-default credentials), like gcloud itself;
# the reminisce-dev key in .env only has storage access. The steps run as reminisce-train.
# In CI GOOGLE_APPLICATION_CREDENTIALS is the workflow's own (Workload Identity Federation),
# so it is kept there.
if [ -n "${GITHUB_ACTIONS:-}" ]; then
  RUN=(uv run --project src/ml-workflow --frozen python src/ml-workflow/run.py)
else
  RUN=(env -u GOOGLE_APPLICATION_CREDENTIALS uv run --project src/ml-workflow --frozen \
       python src/ml-workflow/run.py)
fi
"${RUN[@]}" submit --inputs-uri "$INPUTS" --models-root "gs://${GCS_BUCKET}/models/recall" \
  --data-version "$DATA_VERSION" --generated "$GENERATED" ${WAIT:+--wait}
