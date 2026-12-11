#!/usr/bin/env bash
# make deploy: build and push every image, upload the runtime data, deploy the Cloud Run
# services and jobs, run the ingestion jobs, print the URLs. Safe to re-run (redeploy).
#
#   deploy.sh [all|build|data|migrate|services|jobs|ingest]   (default: all)
#
# CD (.github/workflows/cd.yml) uses only `build` (then deploys GKE with k8s.sh); the other steps
# are the manual path for the Cloud Run fallback. `migrate` re-runs
# the db-init job, which applies db/migrations/*.sql; that job is created by `make gcp-db`, so
# run `make gcp-db` once after pulling a new migration's job script (Milestone 4).
# build refuses a working tree with uncommitted changes under src/ (images are tagged with the
# commit), unless ALLOW_DIRTY=1.
#
# Cloud Run services: recall-service, api-service, data-processor, frontend
# Cloud Run jobs:     data-collector, data-processor-batch (PROCESSOR_MODE=batch), db-init (db.sh)
#
# Data: only synthetic data (seed + generated) and its recorded model responses are uploaded to
# gs://$GCS_BUCKET/$RUNTIME_PREFIX/ and mounted with Cloud Storage FUSE at the same paths the
# containers use locally. Ground truth is never uploaded or mounted. Real families are uploaded
# only if REAL_IN_CLOUD=true (off by default).
source "$(dirname "$0")/common.sh"
STEP="${1:-all}"
TAG="${IMAGE_TAG:-$GIT_COMMIT}"  # IMAGE_TAG=<commit> redeploys images built earlier
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

image() { echo "$REGISTRY/$1:$TAG"; }

build() {
  if [ "${ALLOW_DIRTY:-0}" != 1 ] && [ -n "$(git -C "$ROOT" status --porcelain -- src)" ]; then
    echo "refusing to build: uncommitted changes under src/, but images are tagged $TAG." >&2
    echo "Commit them first, or set ALLOW_DIRTY=1 to build anyway." >&2
    exit 1
  fi
  say "build and push images (linux/amd64, tag $TAG)"
  gcloud auth configure-docker "$GCP_REGION-docker.pkg.dev" --quiet >/dev/null
  local name dockerfile context
  for spec in data-collector:data-collector/Dockerfile:src data-processor:data-processor/Dockerfile:src \
              api-service:api-service/Dockerfile:src recall-service:model-deploy/Dockerfile:src \
              frontend:Dockerfile:src/frontend; do
    IFS=: read -r name dockerfile context <<<"$spec"
    docker buildx build --platform linux/amd64 --provenance=false --push \
      --build-arg "EMBEDDING_MODEL=$EMBEDDING_MODEL" \
      --label "app=reminisce" -f "$ROOT/$context/$dockerfile" -t "$(image "$name")" \
      "$ROOT/$context"
  done
}

upload_data() {
  say "upload runtime data to gs://$GCS_BUCKET/$RUNTIME_PREFIX/ (synthetic only)"
  local dest="gs://$GCS_BUCKET/$RUNTIME_PREFIX"
  gcloud storage rsync "$ROOT/data/synthetic" "$dest/synthetic" --recursive \
    --exclude '.*\.dvc$|.*\.gitignore$' --quiet
  for scope in synthetic generated; do
    [ -d "$ROOT/data/cache/$scope" ] &&
      gcloud storage rsync "$ROOT/data/cache/$scope" "$dest/cache/$scope" --recursive --quiet
  done
  if [ "$REAL_IN_CLOUD" = true ]; then
    echo "REAL_IN_CLOUD=true: uploading real families to the private bucket"
    gcloud storage rsync "$ROOT/data/raw/real" "$dest/real" --recursive --quiet
  fi
}

# Apply db/migrations/*.sql (idempotent) by re-running the db-init job that db.sh deployed; the
# job skips init.sql on a database that already has the schema.
migrate() {
  say "schema migrations via Cloud Run Job db-init"
  "${G[@]}" run jobs describe db-init --region "$GCP_REGION" >/dev/null 2>&1 ||
    { echo "job db-init not found: run make gcp-db first" >&2; exit 1; }
  gcloud storage cp "$ROOT/db/migrations/"*.sql "gs://$GCS_BUCKET/$RUNTIME_PREFIX/db/" --quiet
  deploy_db_init_job
  "${G[@]}" run jobs execute db-init --region "$GCP_REGION" --wait
}

# Environment shared by the Python services (reminisce_common.config.Settings), as YAML.
settings_env() {
  cat <<EOF
POSTGRES_USER: "$DB_USER"
POSTGRES_DB: "$DB_NAME"
POSTGRES_HOST: "/cloudsql/$SQL_CONN"
POSTGRES_PORT: "5432"
MOCK_MODELS: "$MOCK_MODELS"
TRANSCRIBE_MODEL: "$TRANSCRIBE_MODEL"
VLM_MODEL: "$VLM_MODEL"
EXTRACTION_MODEL: "$EXTRACTION_MODEL"
EMBEDDING_MODEL: "$EMBEDDING_MODEL"
SYNTHETIC_DIR: "/data/synthetic"
SYNTHETIC_SETS: "$SYNTHETIC_SETS"
GENERATED_DIR: "/data/synthetic/generated"
REAL_DIR: "/data/raw/real"
REAL_DVC_FILE: "/data/raw/real.dvc"
CACHE_DIR: "/data/cache"
UPLOAD_DIR: "/tmp/uploads"
LOG_DIR: "/tmp/logs"
LOG_LEVEL: "INFO"
STORAGE_BACKEND: "local"
GCS_BUCKET: "$GCS_BUCKET"
GIT_COMMIT: "$TAG"
GCP_PROJECT: "$GCP_PROJECT"
PUBLIC_DEMO: "$PUBLIC_DEMO"
SESSION_COOKIE_SECURE: "true"
ADAPTIVE_START_LEVELS: "$ADAPTIVE_START_LEVELS"
EOF
}

# --add-volume/--add-volume-mount flags: runtime data mounted read-only at the local paths.
mounts() {
  local flags=()
  for spec in "$@"; do
    local name="${spec%%=*}" path="${spec#*=}"
    flags+=(--add-volume "name=$name,type=cloud-storage,bucket=$GCS_BUCKET,readonly=true,mount-options=only-dir=$RUNTIME_PREFIX/$name;implicit-dirs")
    flags+=(--add-volume-mount "volume=$name,mount-path=$path")
  done
  printf '%s\n' "${flags[@]}"
}

data_mounts() {
  local specs=(synthetic=/data/synthetic cache=/data/cache)
  [ "$REAL_IN_CLOUD" = true ] && specs+=(real=/data/raw/real)
  mounts "${specs[@]}"
}

# A deploy without --min-instances resets it to 0, so each service is redeployed with the
# value it has now (0 for a new service). That keeps `make demo-warm` through `make deploy`.
min_instances() {
  local n
  n="$("${G[@]}" run services describe "$1" --region "$GCP_REGION" \
    --format 'value(spec.template.metadata.annotations."autoscaling.knative.dev/minScale")' 2>/dev/null)"
  echo "${n:-0}"
}
COMMON_RUN=(--region "$GCP_REGION" --service-account "$RUN_SA_EMAIL" --labels "$LABELS"
            --execution-environment gen2)

deploy_services() {
  local vols=()
  while IFS= read -r line; do vols+=("$line"); done < <(data_mounts)

  say "recall-service"
  # The model to serve: MODEL_URI if set, else the pipeline's production pointer (written by
  # the register step only when a model passes the evaluation gate), else empty, which makes
  # recall-service load the W&B Model Registry `production` alias at startup.
  local model_uri="$MODEL_URI"
  if [ -z "$model_uri" ]; then
    model_uri="$(gcloud storage cat "gs://$GCS_BUCKET/models/recall/production.json" 2>/dev/null |
      python3 -c 'import json,sys; print(json.load(sys.stdin)["model_uri"])' 2>/dev/null || true)"
  fi
  echo "serving model: ${model_uri:-W&B alias production}"
  cat >"$TMP/recall.yaml" <<EOF
RECALL_PORT: "8080"
MODEL_URI: "$model_uri"
RECALL_ARTIFACT: "$RECALL_ARTIFACT"
RECALL_MODEL_ALIAS: "$RECALL_MODEL_ALIAS"
WANDB_PROJECT: "$WANDB_PROJECT"
WANDB_ENTITY: "${WANDB_ENTITY:-}"
WANDB_BASE_URL: "${WANDB_BASE_URL:-}"
LOG_LEVEL: "INFO"
LOG_DIR: "/tmp/logs"
GIT_COMMIT: "$TAG"
GCP_PROJECT: "$GCP_PROJECT"
EOF
  # The W&B key is mounted only when the model comes from the W&B registry.
  local wandb_secret=(--remove-secrets WANDB_API_KEY)
  [ -z "$model_uri" ] && wandb_secret=(--set-secrets WANDB_API_KEY=wandb-api-key:latest)
  "${G[@]}" run deploy recall-service "${COMMON_RUN[@]}" --min-instances "$(min_instances recall-service)" --image "$(image recall-service)" \
    --port 8080 --memory 1Gi --cpu 1 --max-instances "$MAX_INSTANCES" \
    --env-vars-file "$TMP/recall.yaml" "${wandb_secret[@]}" \
    --allow-unauthenticated
  local recall_url; recall_url="$(service_url recall-service)"

  say "data-processor (service; internal callers only)"
  # No startup batch on the service: the data-processor-batch job drains the backlog.
  { settings_env; echo 'PROCESSOR_PORT: "8080"'; echo 'STARTUP_BATCH: "false"'; } >"$TMP/processor.yaml"
  "${G[@]}" run deploy data-processor "${COMMON_RUN[@]}" --min-instances "$(min_instances data-processor)" --image "$(image data-processor)" \
    --port 8080 --memory 2Gi --cpu 1 --max-instances "$MAX_INSTANCES" \
    --env-vars-file "$TMP/processor.yaml" --set-secrets POSTGRES_PASSWORD=db-password:latest \
    --set-cloudsql-instances "$SQL_CONN" "${vols[@]}" --no-allow-unauthenticated
  # The API calls the private processor with an ID token as reminisce-run.
  "${G[@]}" run services add-iam-policy-binding data-processor --region "$GCP_REGION" \
    --member "serviceAccount:$RUN_SA_EMAIL" --role roles/run.invoker >/dev/null

  say "api-service"
  { settings_env
    echo 'API_PORT: "8080"'
    echo "PROCESSOR_URL: \"$(service_url data-processor)\""
    echo "RECALL_SERVICE_URL: \"$recall_url\""
    echo 'RECALL_TIMEOUT_S: "10"'
    echo "PROCESSOR_AUDIENCE: \"$(service_url data-processor)\""
    echo "CHAT_MODEL: \"$CHAT_MODEL\""  # no key in the cloud: replays recorded answers
  } >"$TMP/api.yaml"
  "${G[@]}" run deploy api-service "${COMMON_RUN[@]}" --min-instances "$(min_instances api-service)" --image "$(image api-service)" \
    --port 8080 --memory 2Gi --cpu 1 --max-instances "$MAX_INSTANCES" \
    --env-vars-file "$TMP/api.yaml" --set-secrets POSTGRES_PASSWORD=db-password:latest \
    --set-cloudsql-instances "$SQL_CONN" "${vols[@]}" --allow-unauthenticated

  say "frontend"
  "${G[@]}" run deploy frontend "${COMMON_RUN[@]}" --min-instances "$(min_instances frontend)" --image "$(image frontend)" \
    --port 8080 --memory 512Mi --cpu 1 --max-instances "$MAX_INSTANCES" \
    --set-env-vars "API_UPSTREAM=$(service_url api-service)" --allow-unauthenticated
}

deploy_jobs() {
  local vols=()
  while IFS= read -r line; do vols+=("$line"); done < <(data_mounts)
  settings_env >"$TMP/job.yaml"
  { settings_env; echo 'PROCESSOR_MODE: "batch"'; echo 'PROCESSOR_PORT: "8080"'; } >"$TMP/batch.yaml"

  say "jobs: data-collector, data-processor-batch"
  "${G[@]}" run jobs deploy data-collector "${COMMON_RUN[@]}" --image "$(image data-collector)" \
    --memory 1Gi --cpu 1 --max-retries 0 --task-timeout 900 \
    --env-vars-file "$TMP/job.yaml" --set-secrets POSTGRES_PASSWORD=db-password:latest \
    --set-cloudsql-instances "$SQL_CONN" "${vols[@]}"
  "${G[@]}" run jobs deploy data-processor-batch "${COMMON_RUN[@]}" \
    --image "$(image data-processor)" --memory 2Gi --cpu 2 --max-retries 0 --task-timeout 3600 \
    --env-vars-file "$TMP/batch.yaml" --set-secrets POSTGRES_PASSWORD=db-password:latest \
    --set-cloudsql-instances "$SQL_CONN" "${vols[@]}"
}

ingest() {
  say "run ingestion: data-collector, then data-processor-batch"
  "${G[@]}" run jobs execute data-collector --region "$GCP_REGION" --wait
  "${G[@]}" run jobs execute data-processor-batch --region "$GCP_REGION" --wait
}

urls() {
  say "URLs"
  for s in frontend api-service recall-service data-processor; do
    printf '  %-16s %s\n' "$s" "$(service_url "$s")"
  done
}

case "$STEP" in
  build) build ;;
  data) upload_data ;;
  migrate) migrate ;;
  services) deploy_services; urls ;;
  jobs) deploy_jobs ;;
  ingest) ingest ;;
  all) build; upload_data; migrate; deploy_jobs; ingest; deploy_services; urls ;;
  *) echo "usage: deploy.sh [all|build|data|migrate|services|jobs|ingest]"; exit 2 ;;
esac
