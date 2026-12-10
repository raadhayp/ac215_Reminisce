#!/usr/bin/env bash
# make cicd-setup: let GitHub Actions deploy (GKE from Milestone 5, Cloud Run before) without a
# key file.
#
#   cicd.sh [--set-gh-vars]
#
# Creates (or leaves alone, if present):
#   - Workload Identity pool `$WIF_POOL` and OIDC provider `$WIF_PROVIDER_ID` that trust GitHub's
#     token issuer, and only a token that (all four must hold):
#       * comes from this repository and its owner, by numeric id (repository_id,
#         repository_owner_id; ids survive a rename and cannot be re-registered by someone else)
#       * has a `ref` in $CD_REFS (default refs/heads/main, the default branch from M5)
#       * was issued to the CD workflow or the retrain workflow: workflow_ref starts with
#         <owner>/<repo>/.github/workflows/cd.yml@ or .../retrain.yml@
#     CD runs on workflow_run and workflow_dispatch. Their token's ref is the default branch
#     (workflow_run) or the dispatched ref (workflow_dispatch); both are refs/heads/main
#     once main is the default branch. So ci.yml, a pull request, or a workflow on any
#     other branch cannot get a token for the deploy service account.
#   - service account `$DEPLOY_SA` with only what .github/workflows/cd.yml needs:
#       roles/run.admin                 project  deploy services + jobs, make them public, run db-init
#       roles/artifactregistry.writer   AR repo  push images (deploy.sh build)
#       roles/iam.serviceAccountUser    $RUN_SA  deploy services/jobs that run as reminisce-run
#       roles/storage.objectUser        bucket   upload db/migrations, read the production model pointer
#                                                (condition: runtime/db/ and models/recall/ only)
#       roles/storage.legacyBucketReader bucket  list object names (gcloud storage cp needs it)
#       roles/aiplatform.user           project  submit the training pipeline (retrain.yml)
#       roles/iam.serviceAccountUser    $TRAIN_SA run the pipeline's steps as reminisce-train
#       roles/storage.objectViewer      bucket   datasets/sim-inputs/ only (the latest inputs)
#   - roles/iam.workloadIdentityUser on that service account for the principal set of this
#     repository's id (the provider's condition above is checked first)
# The roles CD needs for the GKE deployment (pulumi up) are granted by gke_setup.sh.
# Then prints the GitHub Actions variables cd.yml reads, and sets them with `gh variable set`
# when run with --set-gh-vars. Every IAM change is printed before it is made. Safe to re-run.
# `make cloud-teardown` removes these resources.
source "$(dirname "$0")/common.sh"
SET_GH_VARS=false
[ "${1:-}" = "--set-gh-vars" ] && SET_GH_VARS=true

WIF_POOL="${WIF_POOL:-github}"
WIF_PROVIDER_ID="${WIF_PROVIDER_ID:-reminisce-github}"
DEPLOY_SA_NAME="${DEPLOY_SA_NAME:-reminisce-deploy}"
DEPLOY_SA_EMAIL="$DEPLOY_SA_NAME@$GCP_PROJECT.iam.gserviceaccount.com"
# Branches CD may deploy from (space-separated refs; milestone4 until M4, main from M5).
CD_REFS="${CD_REFS:-refs/heads/main}"
# owner/repo from the git remote (override with GITHUB_REPOSITORY), and its numeric ids
REPO="${GITHUB_REPOSITORY:-$(gh repo view --json nameWithOwner --jq .nameWithOwner)}"
[ -n "$REPO" ] || { echo "could not read the GitHub repository (gh auth login?)" >&2; exit 1; }
REPO_ID="$(gh api "repos/$REPO" --jq .id)"
OWNER_ID="$(gh api "repos/$REPO" --jq .owner.id)"
# shellcheck disable=SC2086  # word splitting of CD_REFS is the point
REF_LIST="$(printf "'%s'," $CD_REFS)"  # 'refs/heads/a','refs/heads/b',
CONDITION="assertion.repository_id == '$REPO_ID' && assertion.repository_owner_id == '$OWNER_ID' && assertion.ref in [${REF_LIST%,}] && (assertion.workflow_ref.startsWith('$REPO/.github/workflows/cd.yml@') || assertion.workflow_ref.startsWith('$REPO/.github/workflows/retrain.yml@'))"
PROJECT_NUMBER="$("${G[@]}" projects describe "$GCP_PROJECT" --format 'value(projectNumber)')"
POOL_NAME="projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/$WIF_POOL"
PROVIDER_NAME="$POOL_NAME/providers/$WIF_PROVIDER_ID"
PRINCIPAL="principalSet://iam.googleapis.com/$POOL_NAME/attribute.repository_id/$REPO_ID"

iam() {  # print an IAM change, then make it
  echo "  IAM: $*"
  "$@" >/dev/null
}

say "APIs: IAM, IAM Credentials, Security Token Service"
"${G[@]}" services enable iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com

say "Workload Identity pool $WIF_POOL"
state="$("${G[@]}" iam workload-identity-pools describe "$WIF_POOL" --location global \
  --format 'value(state)' 2>/dev/null || true)"
case "$state" in
  ACTIVE) echo "exists" ;;
  DELETED) "${G[@]}" iam workload-identity-pools undelete "$WIF_POOL" --location global ;;  # 30-day soft delete
  *) "${G[@]}" iam workload-identity-pools create "$WIF_POOL" --location global \
       --display-name "GitHub Actions" ;;
esac

say "OIDC provider $WIF_PROVIDER_ID"
echo "  condition: $CONDITION"
PROVIDER_FLAGS=(--location global --workload-identity-pool "$WIF_POOL"
  --issuer-uri "https://token.actions.githubusercontent.com"
  --attribute-mapping "google.subject=assertion.sub,attribute.repository_id=assertion.repository_id,attribute.repository_owner_id=assertion.repository_owner_id,attribute.ref=assertion.ref,attribute.workflow_ref=assertion.workflow_ref"
  --attribute-condition "$CONDITION")
state="$("${G[@]}" iam workload-identity-pools providers describe "$WIF_PROVIDER_ID" \
  --location global --workload-identity-pool "$WIF_POOL" --format 'value(state)' 2>/dev/null || true)"
case "$state" in
  ACTIVE) "${G[@]}" iam workload-identity-pools providers update-oidc "$WIF_PROVIDER_ID" "${PROVIDER_FLAGS[@]}" ;;
  DELETED) "${G[@]}" iam workload-identity-pools providers undelete "$WIF_PROVIDER_ID" \
             --location global --workload-identity-pool "$WIF_POOL"
           "${G[@]}" iam workload-identity-pools providers update-oidc "$WIF_PROVIDER_ID" "${PROVIDER_FLAGS[@]}" ;;
  *) "${G[@]}" iam workload-identity-pools providers create-oidc "$WIF_PROVIDER_ID" "${PROVIDER_FLAGS[@]}" ;;
esac

say "service account $DEPLOY_SA_EMAIL"
"${G[@]}" iam service-accounts describe "$DEPLOY_SA_EMAIL" >/dev/null 2>&1 ||
  "${G[@]}" iam service-accounts create "$DEPLOY_SA_NAME" --display-name "Reminisce CD (GitHub Actions)"

say "roles for $DEPLOY_SA_NAME"
MEMBER="serviceAccount:$DEPLOY_SA_EMAIL"
iam "${G[@]}" projects add-iam-policy-binding "$GCP_PROJECT" --member "$MEMBER" \
  --role roles/run.admin --condition None
iam "${G[@]}" artifacts repositories add-iam-policy-binding "$AR_REPO" --location "$GCP_REGION" \
  --member "$MEMBER" --role roles/artifactregistry.writer
iam "${G[@]}" iam service-accounts add-iam-policy-binding "$RUN_SA_EMAIL" --member "$MEMBER" \
  --role roles/iam.serviceAccountUser
# Only the two prefixes CD touches (deploy.sh migrate writes runtime/db/; services reads
# models/recall/production.json), never the DVC remote. Drop the old whole-bucket binding first.
"${G[@]}" storage buckets remove-iam-policy-binding "gs://$GCS_BUCKET" --member "$MEMBER" \
  --role roles/storage.objectUser --condition None >/dev/null 2>&1 || true
PREFIX="projects/_/buckets/$GCS_BUCKET/objects"
iam "${G[@]}" storage buckets add-iam-policy-binding "gs://$GCS_BUCKET" --member "$MEMBER" \
  --role roles/storage.objectUser \
  --condition "title=cd-db-and-models-only,description=CD writes migrations and reads the model pointer,expression=resource.name.startsWith(\"$PREFIX/$RUNTIME_PREFIX/db/\") || resource.name.startsWith(\"$PREFIX/models/recall/\")"
# `gcloud storage cp` into a folder lists the bucket first; legacyBucketReader allows listing
# object names (and reading bucket metadata) only, never object contents. Same as reminisce-run.
iam "${G[@]}" storage buckets add-iam-policy-binding "gs://$GCS_BUCKET" --member "$MEMBER" \
  --role roles/storage.legacyBucketReader --condition None

# retrain.yml: submit the Vertex AI pipeline as reminisce-train, on the recorded inputs.
iam "${G[@]}" projects add-iam-policy-binding "$GCP_PROJECT" --member "$MEMBER" \
  --role roles/aiplatform.user --condition None
iam "${G[@]}" iam service-accounts add-iam-policy-binding "$TRAIN_SA_EMAIL" --member "$MEMBER" \
  --role roles/iam.serviceAccountUser
iam "${G[@]}" storage buckets add-iam-policy-binding "gs://$GCS_BUCKET" --member "$MEMBER" \
  --role roles/storage.objectViewer \
  --condition "title=retrain-inputs-only,description=retrain reads the recorded simulator inputs,expression=resource.name.startsWith(\"$PREFIX/datasets/sim-inputs/\")"

say "cd.yml and retrain.yml in $REPO (id $REPO_ID) may act as $DEPLOY_SA_NAME"
iam "${G[@]}" iam service-accounts add-iam-policy-binding "$DEPLOY_SA_EMAIL" \
  --member "$PRINCIPAL" --role roles/iam.workloadIdentityUser

# What cd.yml reads (Settings > Secrets and variables > Actions > Variables). None is secret.
VARS=(
  "GCP_PROJECT=$GCP_PROJECT"
  "GCP_REGION=$GCP_REGION"
  "GCS_BUCKET=$GCS_BUCKET"
  "WIF_PROVIDER=$PROVIDER_NAME"
  "DEPLOY_SA=$DEPLOY_SA_EMAIL"
  "WANDB_ENTITY=${WANDB_ENTITY:-}"
  "WANDB_BASE_URL=${WANDB_BASE_URL:-}"
)
say "GitHub Actions variables for $REPO"
for kv in "${VARS[@]}"; do
  echo "  ${kv%%=*}=${kv#*=}"
  if $SET_GH_VARS && [ -n "${kv#*=}" ]; then
    gh variable set "${kv%%=*}" --repo "$REPO" --body "${kv#*=}"
  fi
done
$SET_GH_VARS || echo "Set them with: bash src/deployment/scripts/cicd.sh --set-gh-vars"
