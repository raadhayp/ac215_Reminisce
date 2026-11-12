#!/usr/bin/env bash
# One Vertex AI custom training job (CPU) for the selected model (configs/recall.yaml).
#
# 1. push the model-training image to Artifact Registry
# 2. upload the simulated dataset (data/simulated/current) to gs://$GCS_BUCKET/datasets/sim/<version>/
#    unless it is already there
# 3. render vertex/job.yaml and create the job as TRAIN_SA (reminisce-train), labelled app=reminisce
# The job logs to W&B online with the key from Secret Manager. Does not wait for the job.
set -euo pipefail
: "${GCP_PROJECT:?set GCP_PROJECT}" "${GCS_BUCKET:?set GCS_BUCKET}"
export GCP_PROJECT WANDB_ENTITY="${WANDB_ENTITY:-}" WANDB_BASE_URL="${WANDB_BASE_URL:-}"
export WANDB_PROJECT="${WANDB_PROJECT:-reminisce-recall}" TRAIN_SA="${TRAIN_SA:-reminisce-train}"
REGION="${GCP_REGION:-us-east1}"
SIM_DIR="${SIM_DIR:-data/simulated/current}"

[ -f "$SIM_DIR/manifest.json" ] || make simulate
VERSION="$(python3 -c "import json;print(json.load(open('$SIM_DIR/manifest.json'))['data_version'])")"
export DATA_URI="gs://${GCS_BUCKET}/datasets/sim/${VERSION}"
if ! gcloud storage ls "${DATA_URI}/manifest.json" >/dev/null 2>&1; then
  gcloud storage rsync -r "$SIM_DIR" "$DATA_URI" --quiet
fi

export IMAGE="$(bash src/model-training/vertex/push_image.sh | tail -1)"
STAMP="$(date -u +%Y%m%d-%H%M%S)"
export OUT_URI="gs://${GCS_BUCKET}/training-runs/vertex-${STAMP}/model"
SPEC="$(mktemp)"
envsubst < src/model-training/vertex/job.yaml > "$SPEC"
gcloud ai custom-jobs create --project "$GCP_PROJECT" --region "$REGION" \
  --display-name "reminisce-recall-train-${STAMP}" --labels app=reminisce --config "$SPEC"
rm -f "$SPEC"
echo "model will be written to: $OUT_URI"
echo "follow: gcloud ai custom-jobs list --region $REGION --project $GCP_PROJECT --limit 3"
echo "console: https://console.cloud.google.com/vertex-ai/training/custom-jobs?project=$GCP_PROJECT"
