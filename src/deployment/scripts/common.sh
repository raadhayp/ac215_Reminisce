#!/usr/bin/env bash
# Shared settings for every deployment script. Sourced, never run directly.
# Precedence for every setting: the environment (CD sets GitHub Actions variables), then .env
# (project, region, bucket, W&B, embedding model), then src/deployment/config.env if present,
# then the defaults in config.env.example. Prints nothing secret.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
DEPLOY_DIR="$ROOT/src/deployment"
# Settings files, without overriding anything already set in the environment
# (precedence: environment, then config.env, then config.env.example).
load_defaults() {
  local line key
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line%%#*}"
    line="$(echo "$line" | xargs)"
    [ -z "$line" ] && continue
    key="${line%%=*}"
    [ -n "${!key+x}" ] || export "$line"
  done <"$1"
}
# From .env only the cloud keys, and only if the environment does not set them (CD passes
# them as GitHub Actions variables and has no .env). A here-string, not `<(...)`: macOS bash
# 3.2 reads nothing from process substitution.
if [ -f "$ROOT/.env" ]; then
  load_defaults /dev/stdin <<<"$(grep -E '^(GCP_PROJECT|GCP_REGION|GCS_BUCKET|WANDB_ENTITY|WANDB_BASE_URL|EMBEDDING_MODEL)=' "$ROOT/.env")"
fi
[ -f "$DEPLOY_DIR/config.env" ] && load_defaults "$DEPLOY_DIR/config.env"
load_defaults "$DEPLOY_DIR/config.env.example"

: "${GCP_PROJECT:?set GCP_PROJECT in .env or the environment}"
: "${GCS_BUCKET:?set GCS_BUCKET in .env or the environment}"
GCP_REGION="${GCP_REGION:-us-east1}"
EMBEDDING_MODEL="${EMBEDDING_MODEL:-BAAI/bge-small-en-v1.5}"
REGISTRY="$GCP_REGION-docker.pkg.dev/$GCP_PROJECT/$AR_REPO"
RUN_SA_EMAIL="$RUN_SA@$GCP_PROJECT.iam.gserviceaccount.com"
TRAIN_SA_EMAIL="$TRAIN_SA@$GCP_PROJECT.iam.gserviceaccount.com"
SQL_CONN="$GCP_PROJECT:$GCP_REGION:$SQL_INSTANCE"
LABELS="app=reminisce"
GIT_COMMIT="$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo unknown)"
G=(gcloud --project "$GCP_PROJECT" --quiet)

say() { printf '\n== %s\n' "$*"; }

# Cloud Run URL of a service, or empty if it does not exist yet.
service_url() {
  "${G[@]}" run services describe "$1" --region "$GCP_REGION" --format 'value(status.url)' 2>/dev/null || true
}

# The db-init Cloud Run Job (db.sh and deploy.sh migrate). Deployed on every migration so the
# job always runs the current script: init.sql only on an empty database, then every migration
# (idempotent) with set -e, so any failing statement fails the job.
PG_IMAGE="pgvector/pgvector:0.8.7-pg17-bookworm@sha256:7d0a41464797aeb9862dfdc0bbf1526b82cfd324cdd8036df19e3545f4a9ccb8"
deploy_db_init_job() {
  SCRIPT='set -e; if [ -n "$(psql -tAc "select to_regclass('"'"'public.families'"'"')")" ]; then echo "schema already applied"; else psql -v ON_ERROR_STOP=1 -f /init/init.sql; echo "schema applied"; fi; for f in /init/m*.sql; do psql -v ON_ERROR_STOP=1 -f "$f"; echo "migration $f applied"; done'
  "${G[@]}" run jobs deploy db-init --region "$GCP_REGION" --image "$PG_IMAGE" \
    --service-account "$RUN_SA_EMAIL" --labels "$LABELS" \
    --set-cloudsql-instances "$SQL_CONN" --max-retries 0 --task-timeout 300 \
    --set-env-vars "PGHOST=/cloudsql/$SQL_CONN,PGUSER=$DB_USER,PGDATABASE=$DB_NAME" \
    --set-secrets PGPASSWORD=db-password:latest \
    --add-volume "name=init,type=cloud-storage,bucket=$GCS_BUCKET,readonly=true,mount-options=only-dir=$RUNTIME_PREFIX/db" \
    --add-volume-mount volume=init,mount-path=/init \
    --command sh --args="^@^-c@$SCRIPT"
}
