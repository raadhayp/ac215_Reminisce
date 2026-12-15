#!/usr/bin/env bash
# make k8s-setup: one-time project setup for the GKE deployment (Milestone 5). Safe to re-run.
#
# Everything here needs project-level IAM, so it is run once by a project owner, and the Pulumi
# program (src/deployment/pulumi) never has to grant roles:
#   - the Kubernetes Engine and Compute APIs
#   - service account reminisce-gke-node for the nodes, with only what a node needs (write logs
#     and metrics, pull images from our Artifact Registry repository). The default Compute
#     Engine account would have Editor on the project.
#   - secret pulumi-passphrase: encrypts the secrets in the Pulumi state (the database
#     password), kept in Secret Manager so neither a laptop nor GitHub holds a copy
#   - roles/storage.objectUser for reminisce-run on the bucket's uploads/ only: on GKE, uploads
#     by members of a private family are stored there (api-service writes, data-processor reads)
#   - roles for reminisce-deploy, so CD (.github/workflows/cd.yml) can run `pulumi up`:
#       roles/container.admin              project   create and update the cluster, node pool
#                                                    and every Kubernetes object
#       roles/compute.publicIpAdmin        project   reserve the frontend's static IP
#       roles/iam.serviceAccountUser       node SA   create nodes that run as reminisce-gke-node
#       roles/iam.serviceAccountAdmin      run SA    the Workload Identity binding on reminisce-run
#       roles/secretmanager.secretAccessor db-password, pulumi-passphrase, openai-api-key
#       roles/storage.objectUser           bucket    pulumi/ only (the Pulumi state)
# Every IAM change is printed before it is made.
source "$(dirname "$0")/common.sh"

NODE_SA=reminisce-gke-node
NODE_SA_EMAIL="$NODE_SA@$GCP_PROJECT.iam.gserviceaccount.com"
DEPLOY_SA_EMAIL="${DEPLOY_SA_NAME:-reminisce-deploy}@$GCP_PROJECT.iam.gserviceaccount.com"

iam() {  # print an IAM change, then make it
  echo "  IAM: $*"
  "$@" >/dev/null
}

say "APIs: Kubernetes Engine, Compute Engine"
"${G[@]}" services enable container.googleapis.com compute.googleapis.com

say "service account $NODE_SA (GKE nodes)"
if ! "${G[@]}" iam service-accounts describe "$NODE_SA_EMAIL" >/dev/null 2>&1; then
  "${G[@]}" iam service-accounts create "$NODE_SA" --display-name "Reminisce GKE nodes"
  sleep 10  # a new service account takes a few seconds to appear in IAM
fi
# Google's minimal set for GKE nodes, plus reading our images.
for role in roles/logging.logWriter roles/monitoring.metricWriter roles/monitoring.viewer \
            roles/stackdriver.resourceMetadata.writer roles/autoscaling.metricsWriter; do
  iam "${G[@]}" projects add-iam-policy-binding "$GCP_PROJECT" \
    --member "serviceAccount:$NODE_SA_EMAIL" --role "$role" --condition None
done
iam "${G[@]}" artifacts repositories add-iam-policy-binding "$AR_REPO" --location "$GCP_REGION" \
  --member "serviceAccount:$NODE_SA_EMAIL" --role roles/artifactregistry.reader

say "uploads/ for $RUN_SA (private families upload through the GKE app)"
PREFIX="projects/_/buckets/$GCS_BUCKET/objects"
iam "${G[@]}" storage buckets add-iam-policy-binding "gs://$GCS_BUCKET" \
  --member "serviceAccount:$RUN_SA_EMAIL" --role roles/storage.objectUser \
  --condition "title=uploads-only,description=app uploads from signed-in families,expression=resource.name.startsWith(\"$PREFIX/uploads/\")"

say "secret pulumi-passphrase"
if ! "${G[@]}" secrets describe pulumi-passphrase >/dev/null 2>&1; then
  # Random, straight into Secret Manager; never printed or written to disk.
  openssl rand -base64 33 | tr -d '/+=\n' | head -c 32 |
    "${G[@]}" secrets create pulumi-passphrase --replication-policy automatic \
      --labels "$LABELS" --data-file=-
fi

say "roles for $DEPLOY_SA_EMAIL (CD runs pulumi up)"
if "${G[@]}" iam service-accounts describe "$DEPLOY_SA_EMAIL" >/dev/null 2>&1; then
  MEMBER="serviceAccount:$DEPLOY_SA_EMAIL"
  for role in roles/container.admin roles/compute.publicIpAdmin; do
    iam "${G[@]}" projects add-iam-policy-binding "$GCP_PROJECT" --member "$MEMBER" \
      --role "$role" --condition None
  done
  iam "${G[@]}" iam service-accounts add-iam-policy-binding "$NODE_SA_EMAIL" --member "$MEMBER" \
    --role roles/iam.serviceAccountUser
  iam "${G[@]}" iam service-accounts add-iam-policy-binding "$RUN_SA_EMAIL" --member "$MEMBER" \
    --role roles/iam.serviceAccountAdmin
  secrets=(db-password pulumi-passphrase)
  # Optional: live Ask answers (Pulumi config chatDailyLimit above 0).
  "${G[@]}" secrets describe openai-api-key >/dev/null 2>&1 && secrets+=(openai-api-key)
  for secret in "${secrets[@]}"; do
    iam "${G[@]}" secrets add-iam-policy-binding "$secret" --member "$MEMBER" \
      --role roles/secretmanager.secretAccessor
  done
  iam "${G[@]}" storage buckets add-iam-policy-binding "gs://$GCS_BUCKET" --member "$MEMBER" \
    --role roles/storage.objectUser \
    --condition "title=cd-pulumi-state,description=CD reads and writes the Pulumi state,expression=resource.name.startsWith(\"$PREFIX/pulumi/\")"
else
  echo "  $DEPLOY_SA_EMAIL does not exist yet: run make cicd-setup, then this again."
fi

say "next"
echo "  make k8s-up        # pulumi up: cluster, node pool, workloads (about 10 minutes)"
