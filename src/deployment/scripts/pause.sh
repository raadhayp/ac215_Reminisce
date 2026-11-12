#!/usr/bin/env bash
# make cloud-pause / make cloud-resume: stop or start Cloud SQL (the only always-on cost).
# Cloud Run scales to zero by itself. While paused the app's pages load but API calls fail.
#   pause.sh pause|resume
source "$(dirname "$0")/common.sh"
case "${1:-}" in
  pause) policy=NEVER ;;
  resume) policy=ALWAYS ;;
  *) echo "usage: pause.sh pause|resume"; exit 2 ;;
esac
"${G[@]}" sql instances patch "$SQL_INSTANCE" --activation-policy "$policy"
say "Cloud SQL $SQL_INSTANCE activation policy: $policy"
