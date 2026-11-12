#!/usr/bin/env bash
# make gcp-monitoring: log-based metrics, the dashboard and the 5xx alert. Safe to re-run.
# Config files: src/deployment/monitoring/ (metrics/*.yaml, dashboard.json, alert_api_5xx.json).
source "$(dirname "$0")/common.sh"
MON="$DEPLOY_DIR/monitoring"

say "log-based metrics"
for file in "$MON"/metrics/*.yaml; do
  name="$(basename "$file" .yaml)"
  if "${G[@]}" logging metrics describe "$name" >/dev/null 2>&1; then
    "${G[@]}" logging metrics update "$name" --config-from-file "$file" >/dev/null
  else
    "${G[@]}" logging metrics create "$name" --config-from-file "$file" >/dev/null
  fi
  echo "  $name"
done

say "dashboard"
existing="$("${G[@]}" monitoring dashboards list --filter 'displayName="Reminisce (M3)"' --format 'value(name)')"
[ -n "$existing" ] && "${G[@]}" monitoring dashboards delete "$existing" >/dev/null
"${G[@]}" monitoring dashboards create --config-from-file "$MON/dashboard.json" >/dev/null
id="$("${G[@]}" monitoring dashboards list --filter 'displayName="Reminisce (M3)"' --format 'value(name)' | sed 's|.*/||')"
echo "  https://console.cloud.google.com/monitoring/dashboards/builder/$id?project=$GCP_PROJECT"

say "alert policy (api-service 5xx)"
if ! "${G[@]}" alpha monitoring policies list --format 'value(displayName)' |
     grep -qx "Reminisce api-service 5xx responses"; then
  "${G[@]}" alpha monitoring policies create --policy-from-file "$MON/alert_api_5xx.json" >/dev/null
fi
echo "  https://console.cloud.google.com/monitoring/alerting?project=$GCP_PROJECT"
