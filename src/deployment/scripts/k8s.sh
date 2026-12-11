#!/usr/bin/env bash
# make k8s-*: run the Pulumi program (src/deployment/pulumi) and kubectl against the GKE cluster.
#
#   k8s.sh preview      show what `up` would change
#   k8s.sh up           create or update the cluster, node pool and workloads (IMAGE_TAG or HEAD)
#   k8s.sh creds        point kubectl at the cluster (gcloud container clusters get-credentials)
#   k8s.sh status       nodes, pods, services and the public URL (with the certificate's status)
#   k8s.sh url          the public HTTPS URL
#   k8s.sh scale-demo   scale api-service up so the autoscaler adds nodes, then back down;
#                       the log goes to docs/examples/k8s_scaling.log
#   k8s.sh smoke        curl the public URL: page, API health, one family's memories
#   k8s.sh down         delete everything the program created (asks first; YES=1 skips that)
#
# The Pulumi state lives in our bucket (gs://$GCS_BUCKET/pulumi), not Pulumi Cloud, and is
# encrypted with the passphrase in Secret Manager (pulumi-passphrase, from gke_setup.sh), so a
# laptop and CD (.github/workflows/cd.yml) share one state with no extra account or secret.
source "$(dirname "$0")/common.sh"
CMD="${1:-status}"
STACK=prod
PULUMI_DIR="$DEPLOY_DIR/pulumi"
export IMAGE_TAG="${IMAGE_TAG:-$GIT_COMMIT}"
ZONE="$(awk '/gcp:zone:/ {print $2}' "$PULUMI_DIR/Pulumi.$STACK.yaml")"
CLUSTER=reminisce
NS=reminisce

pulumi_env() {
  export PULUMI_BACKEND_URL="gs://$GCS_BUCKET/pulumi"
  PULUMI_CONFIG_PASSPHRASE="$("${G[@]}" secrets versions access latest --secret pulumi-passphrase)"
  export PULUMI_CONFIG_PASSPHRASE
  export PULUMI_SKIP_UPDATE_CHECK=true
  cd "$PULUMI_DIR"
  pulumi stack select --create "$STACK" >/dev/null
}

creds() {
  "${G[@]}" container clusters get-credentials "$CLUSTER" --zone "$ZONE" >/dev/null
}

# Fail fast if IMAGE_TAG was never built (make deploy STEP=build, or CD): otherwise the new pods
# sit in ImagePullBackOff and pulumi up times out after ten minutes.
require_images() {
  local name
  for name in frontend api-service recall-service data-processor; do
    "${G[@]}" artifacts docker images describe "$REGISTRY/$name:$IMAGE_TAG" >/dev/null 2>&1 || {
      echo "no image $REGISTRY/$name:$IMAGE_TAG: build it first (make deploy STEP=build)" >&2
      exit 1
    }
  done
}

cert() {  # a field of the frontend's Google-managed certificate
  kubectl -n "$NS" get managedcertificate frontend-cert -o jsonpath="{$1}" 2>/dev/null
}

public_url() {
  echo "https://$(cert .spec.domains[0])"
}

status() {
  creds
  say "nodes"; kubectl get nodes -o wide
  say "pods"; kubectl -n "$NS" get pods -o wide
  say "deployments"; kubectl -n "$NS" get deployments
  say "services"; kubectl -n "$NS" get services
  say "URL"; echo "$(public_url)  (certificate: $(cert .status.certificateStatus))"
}

# Manual scaling, recorded: more api-service replicas than one node holds leaves pods Pending,
# the cluster autoscaler adds nodes for them, and scaling back lets it remove the extra nodes.
scale_demo() {
  local n="${REPLICAS:-6}" log="$ROOT/docs/examples/k8s_scaling.log"
  creds
  {
    echo "# k8s scaling demo, $(date -u +%Y-%m-%dT%H:%M:%SZ), cluster $CLUSTER ($ZONE)"
    say "before"; kubectl get nodes; kubectl -n "$NS" get deployment api-service
    say "kubectl scale deployment api-service --replicas=$n"
    kubectl -n "$NS" scale deployment api-service --replicas="$n"
    sleep 20
    say "pods 20 s later (Pending = no room on the current nodes)"
    kubectl -n "$NS" get pods -l app=api-service -o wide
    say "waiting for every replica to be ready (the autoscaler adds nodes)"
    kubectl -n "$NS" rollout status deployment api-service --timeout=15m
    kubectl get nodes; kubectl -n "$NS" get pods -l app=api-service -o wide
    say "kubectl scale deployment api-service --replicas=1"
    kubectl -n "$NS" scale deployment api-service --replicas=1
    kubectl -n "$NS" rollout status deployment api-service --timeout=5m
    kubectl -n "$NS" get pods -l app=api-service
    echo "(the autoscaler removes the idle nodes after about 10 minutes: make k8s-status)"
  } 2>&1 | tee "$log"
  echo "log: $log"
}

# The same reads as smoke.sh (Cloud Run), through the public frontend: nginx -> api-service ->
# recall-service and Cloud SQL. Exits non-zero on any failed call, so CD fails a broken deploy.
# Until the managed certificate is active (only after the very first deploy), it goes through
# a port-forward to the frontend Service instead of the public HTTPS URL.
smoke() {
  creds
  local url family="${SMOKE_FAMILY:-fam-russo}"
  if [ "$(cert .status.certificateStatus)" = Active ]; then
    url="$(public_url)"
  else
    echo "certificate not active yet ($(cert .status.certificateStatus)): testing via port-forward"
    kubectl -n "$NS" port-forward service/frontend 18080:80 >/dev/null 2>&1 &
    trap 'kill $! 2>/dev/null' EXIT
    sleep 3
    url="http://127.0.0.1:18080"
  fi
  echo; echo "\$ curl -s $url/  (the app shell)"
  curl -sS --fail --max-time 60 -o /dev/null -w 'HTTP %{http_code}\n' "$url/"
  for path in health "families/$family/adaptive/next-cue" "families/$family/review" \
              "families/$family/media-flags"; do
    echo; echo "\$ curl -s $url/api/$path"
    curl -sS --fail-with-body --max-time 60 "$url/api/$path" | python3 -m json.tool | head -40
  done
}

case "$CMD" in
  preview) pulumi_env; pulumi preview --stack "$STACK" --diff ;;
  up) require_images; pulumi_env; pulumi up --stack "$STACK" --yes --skip-preview
      pulumi stack output frontend_url ;;
  url) creds; public_url ;;
  creds) creds ;;
  status) status ;;
  scale-demo) scale_demo ;;
  smoke) smoke ;;
  down) pulumi_env; pulumi destroy --stack "$STACK" ${YES:+--yes} ;;
  *) echo "usage: k8s.sh [preview|up|creds|status|url|scale-demo|smoke|down]"; exit 2 ;;
esac
