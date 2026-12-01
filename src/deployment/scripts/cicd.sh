#!/usr/bin/env bash
# make cicd-setup: let GitHub Actions deploy to Cloud Run without a key file.
#
#   cicd.sh [--set-gh-vars]
#
# Creates (or leaves alone, if present):
#   - Workload Identity pool `$WIF_POOL` and OIDC provider `$WIF_PROVIDER_ID` that trust GitHub's
#     token issuer, and only tokens whose `repository` claim is this repository
#   - service account `$DEPLOY_SA` with only what .github/workflows/cd.yml needs:
#       roles/run.admin                 project  deploy services + jobs, make them public, run db-init
#       roles/artifactregistry.writer   AR repo  push images (deploy.sh build)
#       roles/iam.serviceAccountUser    $RUN_SA  deploy services/jobs that run as reminisce-run
#       roles/storage.objectUser        bucket   upload db/migrations, read the production model pointer
#   - roles/iam.workloadIdentityUser on that service account for the repository's principal set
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
# owner/repo from the git remote (override with GITHUB_REPOSITORY)
REPO="${GITHUB_REPOSITORY:-$(gh repo view --json nameWithOwner --jq .nameWithOwner)}"
[ -n "$REPO" ] || { echo "could not read the GitHub repository (gh auth login?)" >&2; exit 1; }
PROJECT_NUMBER="$("${G[@]}" projects describe "$GCP_PROJECT" --format 'value(projectNumber)')"
POOL_NAME="projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/$WIF_POOL"
PROVIDER_NAME="$POOL_NAME/providers/$WIF_PROVIDER_ID"
PRINCIPAL="principalSet://iam.googleapis.com/$POOL_NAME/attribute.repository/$REPO"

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

say "OIDC provider $WIF_PROVIDER_ID (only tokens from $REPO)"
PROVIDER_FLAGS=(--location global --workload-identity-pool "$WIF_POOL"
  --issuer-uri "https://token.actions.githubusercontent.com"
  --attribute-mapping "google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.ref=assertion.ref"
  --attribute-condition "assertion.repository == '$REPO'")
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
iam "${G[@]}" storage buckets add-iam-policy-binding "gs://$GCS_BUCKET" --member "$MEMBER" \
  --role roles/storage.objectUser

say "GitHub Actions in $REPO may act as $DEPLOY_SA_NAME"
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
