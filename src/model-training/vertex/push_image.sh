#!/usr/bin/env bash
# Build the model-training image for linux/amd64 (Vertex runs x86) and push it to Artifact
# Registry, tagged with the git commit. Prints the image URI on the last line.
set -euo pipefail
: "${GCP_PROJECT:?set GCP_PROJECT}"
REGION="${GCP_REGION:-us-east1}"
COMMIT="${GIT_COMMIT:-$(git rev-parse --short HEAD)}"
IMAGE="${REGION}-docker.pkg.dev/${GCP_PROJECT}/${AR_REPO:-reminisce}/model-training:${COMMIT}"
gcloud auth configure-docker "${REGION}-docker.pkg.dev" --quiet >/dev/null 2>&1
docker buildx build --platform linux/amd64 -f src/model-training/Dockerfile \
  --build-arg GIT_COMMIT="$COMMIT" -t "$IMAGE" --push src >&2
echo "$IMAGE"
