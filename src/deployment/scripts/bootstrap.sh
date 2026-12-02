#!/usr/bin/env bash
# make gcp-bootstrap: one-time project setup, safe to re-run.
#   APIs; Artifact Registry; service accounts with least privilege; secrets.
#   reminisce-run   (Cloud Run): Cloud SQL client, log writer, read-only on our bucket,
#                   secret accessor on db-password, wandb-api-key (recall-service can load
#                   the W&B `production` model) and openai-api-key if it exists.
#   reminisce-train (Vertex AI): see ../iam_train.sh.
source "$(dirname "$0")/common.sh"

say "enabling APIs"
"${G[@]}" services enable run.googleapis.com sqladmin.googleapis.com \
  artifactregistry.googleapis.com aiplatform.googleapis.com secretmanager.googleapis.com \
  logging.googleapis.com monitoring.googleapis.com iam.googleapis.com \
  cloudresourcemanager.googleapis.com

say "Artifact Registry, reminisce-train and wandb-api-key (iam_train.sh)"
AR_REPO="$AR_REPO" bash "$DEPLOY_DIR/iam_train.sh"

say "service account $RUN_SA"
if ! "${G[@]}" iam service-accounts describe "$RUN_SA_EMAIL" >/dev/null 2>&1; then
  "${G[@]}" iam service-accounts create "$RUN_SA" \
    --display-name "Reminisce Cloud Run services and jobs"
  sleep 10  # a new service account takes a few seconds to appear in IAM
fi
for role in roles/cloudsql.client roles/logging.logWriter roles/monitoring.metricWriter; do
  "${G[@]}" projects add-iam-policy-binding "$GCP_PROJECT" \
    --member "serviceAccount:$RUN_SA_EMAIL" --role "$role" --condition None >/dev/null
done
# Our bucket only, read-only, and only runtime/ and models/: the public services never need
# the DVC remote (real data, ground truth) or the pipeline inputs. legacyBucketReader lets
# Cloud Storage FUSE list the bucket.
PREFIX="projects/_/buckets/$GCS_BUCKET/objects"
"${G[@]}" storage buckets add-iam-policy-binding "gs://$GCS_BUCKET" \
  --member "serviceAccount:$RUN_SA_EMAIL" --role roles/storage.objectViewer \
  --condition "title=runtime-and-models-only,description=Cloud Run reads only runtime data and models,expression=resource.name.startsWith(\"$PREFIX/runtime/\") || resource.name.startsWith(\"$PREFIX/models/\")" >/dev/null
"${G[@]}" storage buckets add-iam-policy-binding "gs://$GCS_BUCKET" \
  --member "serviceAccount:$RUN_SA_EMAIL" --role roles/storage.legacyBucketReader >/dev/null

say "secrets"
if ! "${G[@]}" secrets describe db-password >/dev/null 2>&1; then
  # Random password straight into Secret Manager; it is never printed or written to disk.
  openssl rand -base64 33 | tr -d '/+=\n' | head -c 32 |
    "${G[@]}" secrets create db-password --replication-policy automatic \
      --labels "$LABELS" --data-file=-
fi
if ! "${G[@]}" secrets describe openai-api-key >/dev/null 2>&1; then
  if [ -n "${OPENAI_API_KEY:-}" ]; then
    printf %s "$OPENAI_API_KEY" | "${G[@]}" secrets create openai-api-key \
      --replication-policy automatic --labels "$LABELS" --data-file=-
  else
    echo "openai-api-key: not created (no OPENAI_API_KEY in the environment)."
    echo "  The cloud runs in mock mode and never calls OpenAI; create it only to run real models."
  fi
fi
for secret in db-password openai-api-key wandb-api-key; do
  if "${G[@]}" secrets describe "$secret" >/dev/null 2>&1; then
    "${G[@]}" secrets add-iam-policy-binding "$secret" \
      --member "serviceAccount:$RUN_SA_EMAIL" --role roles/secretmanager.secretAccessor >/dev/null
  fi
done
# data-processor is private: the API calls it with a Google ID token for reminisce-run, which
# needs run.invoker on that one service. The service exists only after the first deploy, so
# re-run this script (make gcp-bootstrap) once after `make deploy` creates it.
say "run.invoker on data-processor for $RUN_SA"
if "${G[@]}" run services describe data-processor --region "$GCP_REGION" >/dev/null 2>&1; then
  "${G[@]}" run services add-iam-policy-binding data-processor --region "$GCP_REGION" \
    --member "serviceAccount:$RUN_SA_EMAIL" --role roles/run.invoker >/dev/null
else
  echo "data-processor is not deployed yet: re-run make gcp-bootstrap after make deploy."
fi
# The deploying user must be allowed to attach the runtime service account.
CALLER="$(gcloud config get-value account 2>/dev/null)"
"${G[@]}" iam service-accounts add-iam-policy-binding "$RUN_SA_EMAIL" \
  --member "user:$CALLER" --role roles/iam.serviceAccountUser >/dev/null
say "bootstrap done: registry $REGISTRY, run SA $RUN_SA_EMAIL, train SA $TRAIN_SA_EMAIL"
