#!/usr/bin/env bash
# E3 tuning sweeps as parallel Vertex AI custom jobs: one CPU job per tunable model family
# (hlr, logistic, lightgbm, mlp), billed to the Google Cloud project.
#
# 1. upload the simulated dataset (SIM_DIR) to gs://$GCS_BUCKET/datasets/sim/<version>/
#    unless it is already there
# 2. push the model-training image (push_image.sh)
# 3. create one job per family; each writes E3-<family>.json to
#    gs://$GCS_BUCKET/experiments/<version>/
# Does not wait. When the jobs finish, copy the results next to E1 and run the rest locally
# (the command is printed at the end). DRY_RUN=1 prints the rendered job specs only.
set -euo pipefail
: "${GCP_PROJECT:?set GCP_PROJECT}" "${GCS_BUCKET:?set GCS_BUCKET}" "${SIM_DIR:?set SIM_DIR}"
: "${RESULTS_DIR:?set RESULTS_DIR (local results folder, e.g. src/model-training/experiments/results/v3)}"
export GCP_PROJECT WANDB_ENTITY="${WANDB_ENTITY:-}" WANDB_BASE_URL="${WANDB_BASE_URL:-}"
export WANDB_PROJECT="${WANDB_PROJECT:-reminisce-recall}" TRAIN_SA="${TRAIN_SA:-reminisce-train}"
export MACHINE_TYPE="${MACHINE_TYPE:-e2-standard-8}"
REGION="${GCP_REGION:-us-east1}"
FAMILIES="${E3_FAMILIES:-hlr logistic lightgbm mlp}"

VERSION="$(python3 -c "import json;print(json.load(open('$SIM_DIR/manifest.json'))['data_version'])")"
export DATA_URI="gs://${GCS_BUCKET}/datasets/sim/${VERSION}"
export RESULTS_URI="gs://${GCS_BUCKET}/experiments/${VERSION}"

if [ "${DRY_RUN:-0}" = 1 ]; then
  export IMAGE="<image pushed by push_image.sh>"
else
  if ! gcloud storage ls "${DATA_URI}/manifest.json" >/dev/null 2>&1; then
    gcloud storage rsync -r "$SIM_DIR" "$DATA_URI" --quiet
  fi
  export IMAGE="$(bash src/model-training/vertex/push_image.sh | tail -1)"
fi

STAMP="$(date -u +%Y%m%d-%H%M%S)"
for family in $FAMILIES; do
  export E3_FAMILY="$family"
  SPEC="$(mktemp)"
  envsubst < src/model-training/vertex/e3_job.yaml > "$SPEC"
  if [ "${DRY_RUN:-0}" = 1 ]; then
    echo "--- E3 job for $family"; cat "$SPEC"
  else
    gcloud ai custom-jobs create --project "$GCP_PROJECT" --region "$REGION" \
      --display-name "reminisce-e3-${family}-${STAMP}" --labels app=reminisce,step=e3 \
      --config "$SPEC"
  fi
  rm -f "$SPEC"
done

echo "results: ${RESULTS_URI}/E3-<family>.json"
echo "follow:  gcloud ai custom-jobs list --region $REGION --project $GCP_PROJECT --filter labels.step=e3"
echo "then:    gcloud storage cp '${RESULTS_URI}/E3-*.json' ${RESULTS_DIR}/ && \\"
echo "         uv run --project src/model-training --frozen python -m trainer experiments \\"
echo "           --data ${SIM_DIR} --steps select,E4,E5,final,policy --results-dir ${RESULTS_DIR}"
