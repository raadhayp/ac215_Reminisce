#!/usr/bin/env bash
# make cloud-teardown: delete every cloud resource the deploy created, EXCEPT the bucket
# (it holds the DVC data, models and pipeline outputs). Asks for confirmation first.
source "$(dirname "$0")/common.sh"
read -r -p "Delete Cloud Run services/jobs, Cloud SQL $SQL_INSTANCE, the $AR_REPO image repo, secrets and service accounts in $GCP_PROJECT? Type 'teardown': " answer
[ "$answer" = teardown ] || { echo "cancelled"; exit 1; }
for s in frontend api-service data-processor recall-service; do
  "${G[@]}" run services delete "$s" --region "$GCP_REGION" 2>/dev/null || true
done
for j in data-collector data-processor-batch db-init; do
  "${G[@]}" run jobs delete "$j" --region "$GCP_REGION" 2>/dev/null || true
done
"${G[@]}" sql instances delete "$SQL_INSTANCE" 2>/dev/null || true
"${G[@]}" artifacts repositories delete "$AR_REPO" --location "$GCP_REGION" 2>/dev/null || true
for secret in db-password openai-api-key wandb-api-key; do
  "${G[@]}" secrets delete "$secret" 2>/dev/null || true
done
for sa in "$RUN_SA_EMAIL" "$TRAIN_SA_EMAIL"; do
  "${G[@]}" iam service-accounts delete "$sa" 2>/dev/null || true
done
say "teardown done; gs://$GCS_BUCKET was kept"
