#!/usr/bin/env bash
# Training-side GCP setup, safe to re-run: Artifact Registry repo, the reminisce-train service
# account with least privilege, and the wandb-api-key secret.
#
#   reminisce-train gets: Vertex AI user (project), object admin on our bucket only, secret
#   accessor on wandb-api-key only, and permission to write logs. Nothing else.
#
# Needs GCP_PROJECT, GCP_REGION, GCS_BUCKET and WANDB_API_KEY in the environment (the Makefile
# loads .env). AR_REPO and TRAIN_SA default to the values in config.env.example. The key is
# piped to Secret Manager and never printed.
set -euo pipefail

: "${GCP_PROJECT:?set GCP_PROJECT}" "${GCS_BUCKET:?set GCS_BUCKET}"
REGION="${GCP_REGION:-us-east1}"
REPO="${AR_REPO:-reminisce}"
SA_NAME="${TRAIN_SA:-reminisce-train}"
SA="${SA_NAME}@${GCP_PROJECT}.iam.gserviceaccount.com"
SECRET="wandb-api-key"
LABELS="app=reminisce"

gcloud services enable aiplatform.googleapis.com artifactregistry.googleapis.com \
  secretmanager.googleapis.com iam.googleapis.com --project "$GCP_PROJECT" --quiet

if ! gcloud artifacts repositories describe "$REPO" --location "$REGION" \
  --project "$GCP_PROJECT" >/dev/null 2>&1; then
  gcloud artifacts repositories create "$REPO" --repository-format docker \
    --location "$REGION" --project "$GCP_PROJECT" --labels "$LABELS" \
    --description "Reminisce container images"
fi

if ! gcloud iam service-accounts describe "$SA" --project "$GCP_PROJECT" >/dev/null 2>&1; then
  gcloud iam service-accounts create "$SA_NAME" --project "$GCP_PROJECT" \
    --display-name "Reminisce training (Vertex AI jobs and pipelines)"
  sleep 10  # a new service account takes a few seconds to be usable in IAM bindings
fi

# Project level: run Vertex jobs and write their logs.
for role in roles/aiplatform.user roles/logging.logWriter; do
  gcloud projects add-iam-policy-binding "$GCP_PROJECT" --member "serviceAccount:$SA" \
    --role "$role" --condition None --quiet >/dev/null
done
# Bucket level only: read datasets, write models and pipeline outputs.
gcloud storage buckets add-iam-policy-binding "gs://$GCS_BUCKET" \
  --member "serviceAccount:$SA" --role roles/storage.objectAdmin --quiet >/dev/null
gcloud storage buckets add-iam-policy-binding "gs://$GCS_BUCKET" \
  --member "serviceAccount:$SA" --role roles/storage.legacyBucketReader --quiet >/dev/null

if ! gcloud secrets describe "$SECRET" --project "$GCP_PROJECT" >/dev/null 2>&1; then
  : "${WANDB_API_KEY:?set WANDB_API_KEY to create the secret}"
  printf %s "$WANDB_API_KEY" | gcloud secrets create "$SECRET" --project "$GCP_PROJECT" \
    --replication-policy automatic --labels "$LABELS" --data-file=-
fi
gcloud secrets add-iam-policy-binding "$SECRET" --project "$GCP_PROJECT" \
  --member "serviceAccount:$SA" --role roles/secretmanager.secretAccessor --quiet >/dev/null

# Vertex runs pipeline steps as reminisce-train, so the caller must be allowed to act as it.
CALLER="$(gcloud config get-value account 2>/dev/null)"
gcloud iam service-accounts add-iam-policy-binding "$SA" --project "$GCP_PROJECT" \
  --member "user:$CALLER" --role roles/iam.serviceAccountUser --quiet >/dev/null

echo "ok: repo $REGION-docker.pkg.dev/$GCP_PROJECT/$REPO, service account $SA, secret $SECRET"
