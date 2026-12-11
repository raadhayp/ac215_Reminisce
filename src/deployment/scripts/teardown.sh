#!/usr/bin/env bash
# make cloud-teardown: delete every cloud resource the deploy created, EXCEPT the bucket
# (it holds the DVC data, models and pipeline outputs). Asks for confirmation first.
source "$(dirname "$0")/common.sh"
read -r -p "Delete the GKE deployment (pulumi destroy), Cloud Run services/jobs, Cloud SQL $SQL_INSTANCE, the $AR_REPO image repo, secrets, service accounts, the CI/CD identity pool and monitoring (metrics, dashboard, alert, channel) in $GCP_PROJECT? Type 'teardown': " answer
[ "$answer" = teardown ] || { echo "cancelled"; exit 1; }
# GKE first: pulumi destroy removes the cluster, node pool, static IP and every Kubernetes
# object, and needs the pulumi-passphrase secret, which is deleted below.
YES=1 bash "$(dirname "$0")/k8s.sh" down || echo "pulumi destroy failed or nothing to destroy"
for s in frontend api-service data-processor recall-service; do
  "${G[@]}" run services delete "$s" --region "$GCP_REGION" 2>/dev/null || true
done
for j in data-collector data-processor-batch db-init; do
  "${G[@]}" run jobs delete "$j" --region "$GCP_REGION" 2>/dev/null || true
done
"${G[@]}" sql instances delete "$SQL_INSTANCE" 2>/dev/null || true
"${G[@]}" artifacts repositories delete "$AR_REPO" --location "$GCP_REGION" 2>/dev/null || true
for secret in db-password openai-api-key wandb-api-key pulumi-passphrase; do
  "${G[@]}" secrets delete "$secret" 2>/dev/null || true
done
for sa in "$RUN_SA_EMAIL" "$TRAIN_SA_EMAIL" "reminisce-gke-node@$GCP_PROJECT.iam.gserviceaccount.com"; do
  "${G[@]}" iam service-accounts delete "$sa" 2>/dev/null || true
done
# CI/CD (cicd.sh): the deploy service account and the GitHub workload identity pool.
DEPLOY_SA_EMAIL="reminisce-deploy@$GCP_PROJECT.iam.gserviceaccount.com"
for role in roles/run.admin roles/container.admin roles/compute.publicIpAdmin roles/aiplatform.user; do
  "${G[@]}" projects remove-iam-policy-binding "$GCP_PROJECT" --member "serviceAccount:$DEPLOY_SA_EMAIL" \
    --role "$role" --condition None >/dev/null 2>&1 || true
done
for role in roles/storage.objectUser roles/storage.objectViewer; do  # the bucket is kept
  gcloud storage buckets remove-iam-policy-binding "gs://$GCS_BUCKET" \
    --member "serviceAccount:$DEPLOY_SA_EMAIL" --role "$role" --all >/dev/null 2>&1 || true
done
gcloud storage buckets remove-iam-policy-binding "gs://$GCS_BUCKET" --member "serviceAccount:$DEPLOY_SA_EMAIL" \
  --role roles/storage.legacyBucketReader --condition None >/dev/null 2>&1 || true
"${G[@]}" iam service-accounts delete "$DEPLOY_SA_EMAIL" 2>/dev/null || true
"${G[@]}" iam workload-identity-pools delete "${WIF_POOL:-github}" --location global 2>/dev/null || true  # 30-day soft delete; cicd.sh undeletes

# Monitoring (monitoring.sh): alert policy first, since it uses the notification channel.
MON="$DEPLOY_DIR/monitoring"
for policy in $("${G[@]}" alpha monitoring policies list \
    --filter 'displayName="Reminisce api-service 5xx responses"' --format 'value(name)'); do
  "${G[@]}" alpha monitoring policies delete "$policy" 2>/dev/null || true
done
for channel in $("${G[@]}" beta monitoring channels list \
    --filter 'displayName:"Reminisce alerts"' --format 'value(name)'); do
  "${G[@]}" beta monitoring channels delete "$channel" --force 2>/dev/null || true
done
for dash in $("${G[@]}" monitoring dashboards list \
    --filter 'displayName="Reminisce (M3)"' --format 'value(name)'); do
  "${G[@]}" monitoring dashboards delete "$dash" 2>/dev/null || true
done
for file in "$MON"/metrics/*.yaml; do
  "${G[@]}" logging metrics delete "$(basename "$file" .yaml)" 2>/dev/null || true
done
say "teardown done; gs://$GCS_BUCKET was kept"
