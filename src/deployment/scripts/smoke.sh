#!/usr/bin/env bash
# make smoke-cloud: call the deployed services and print the responses (screenshot evidence).
#   recall-service: /health, /model, /predict      api-service: /health, /adaptive/next-cue,
#   and one read per M4 table (review queue, media flags), so a missed migration fails CD
#   frontend: / (HTTP 200). Exits non-zero on any failed call, so CD fails on a broken deploy.
source "$(dirname "$0")/common.sh"
FAMILY="${SMOKE_FAMILY:-fam-russo}"
RECALL="$(service_url recall-service)"
API="$(service_url api-service)"
[ -n "$RECALL" ] && [ -n "$API" ] || { echo "not deployed yet: run make deploy"; exit 1; }
show() {  # METHOD URL [JSON body]
  echo; echo "\$ curl -s -X $1 $2${3:+ -d '$3'}"
  curl -sS --fail-with-body --max-time 60 -X "$1" -H 'Content-Type: application/json' \
    ${3:+-d "$3"} "$2" | python3 -m json.tool
}
show GET "$RECALL/health"
show GET "$RECALL/model"
# One memory cued twice before (once unaided, once with hints), last cue 7 days ago.
FEATURES='{"features": {"bias": 1, "sqrt_unaided": 1, "sqrt_hinted": 1, "sqrt_missed": 0, "memory_age_decades": 5.5, "lp_childhood": 0, "lp_young_adult": 0, "lp_midlife": 1, "lp_recent": 0, "emotional_weight": 1, "sqrt_verified_facts": 2, "has_conflict": 0, "n_people": 2, "has_voice_note": 1, "connectivity": 3, "last_hint_level": 1, "log_delta_days": 2.079, "delta_days": 7}}'
show POST "$RECALL/predict" "$FEATURES"
show GET "$API/health"
show GET "$API/families/$FAMILY/adaptive/next-cue"
show GET "$API/families/$FAMILY/review"
show GET "$API/families/$FAMILY/media-flags"
FRONTEND="$(service_url frontend)"
echo; echo "\$ curl -s $FRONTEND/  (the app shell)"
curl -sS --fail --max-time 60 -o /dev/null -w 'HTTP %{http_code}\n' "$FRONTEND/"
