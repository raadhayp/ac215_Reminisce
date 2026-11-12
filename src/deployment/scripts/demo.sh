#!/usr/bin/env bash
# make demo-warm / make demo-cold: keep one instance of each user-facing service running
# (no cold starts during a demo or grading), or let them scale back to zero.
#   demo.sh warm|cold
# Cost of warm, idle (us-east1 list price, request-based billing): $0.0000025 per vCPU-second
# and per GiB-second, i.e. about $1.40 a day for the three services. See docs/deployment.md.
source "$(dirname "$0")/common.sh"
case "${1:-}" in
  warm) min=1 ;;
  cold) min=0 ;;
  *) echo "usage: demo.sh warm|cold"; exit 2 ;;
esac
for s in frontend api-service recall-service; do
  "${G[@]}" run services update "$s" --region "$GCP_REGION" --min-instances "$min" >/dev/null
  printf '  %-15s min-instances=%s\n' "$s" \
    "$("${G[@]}" run services describe "$s" --region "$GCP_REGION" \
       --format 'value(spec.template.metadata.annotations."autoscaling.knative.dev/minScale")')"
done
[ "$min" = 1 ] && echo "Warm. Run 'make demo-cold' after the demo (about \$1.40/day while warm)."
