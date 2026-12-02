#!/usr/bin/env bash
# make gcp-db: Cloud SQL Postgres 17 (smallest tier) + database + user, then the schema.
# The schema (db/init.sql, which also runs CREATE EXTENSION vector) is applied by a one-shot
# Cloud Run Job using the same pgvector image as local Postgres, not by hand. Safe to re-run:
# the job skips init.sql if the tables already exist.
source "$(dirname "$0")/common.sh"

say "Cloud SQL instance $SQL_INSTANCE ($SQL_TIER)"
if ! "${G[@]}" sql instances describe "$SQL_INSTANCE" >/dev/null 2>&1; then
  # Enterprise edition: Postgres 17 defaults to Enterprise Plus, which has no shared-core tiers.
  "${G[@]}" sql instances create "$SQL_INSTANCE" --database-version POSTGRES_17 \
    --edition ENTERPRISE --tier "$SQL_TIER" --region "$GCP_REGION" \
    --storage-type HDD --storage-size 10GB --availability-type zonal --no-backup
fi
# gcloud sql has no --labels flag, so set app=reminisce through the SQL Admin API.
curl -sf -X PATCH -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -H "Content-Type: application/json" -d '{"settings": {"userLabels": {"app": "reminisce"}}}' \
  "https://sqladmin.googleapis.com/v1/projects/$GCP_PROJECT/instances/$SQL_INSTANCE" >/dev/null
"${G[@]}" sql operations wait --timeout 600 \
  "$("${G[@]}" sql operations list --instance "$SQL_INSTANCE" --limit 1 --format 'value(name)')" >/dev/null
"${G[@]}" sql databases describe "$DB_NAME" --instance "$SQL_INSTANCE" >/dev/null 2>&1 ||
  "${G[@]}" sql databases create "$DB_NAME" --instance "$SQL_INSTANCE"
# The password comes from Secret Manager into gcloud's argv via a pipe-free subshell; it is
# not echoed. (gcloud has no --password-file for sql users.)
PASSWORD="$("${G[@]}" secrets versions access latest --secret db-password)"
if "${G[@]}" sql users list --instance "$SQL_INSTANCE" --format 'value(name)' | grep -qx "$DB_USER"; then
  "${G[@]}" sql users set-password "$DB_USER" --instance "$SQL_INSTANCE" --password "$PASSWORD" >/dev/null
else
  "${G[@]}" sql users create "$DB_USER" --instance "$SQL_INSTANCE" --password "$PASSWORD" >/dev/null
fi
unset PASSWORD

say "schema via Cloud Run Job db-init"
gcloud storage cp "$ROOT/db/init.sql" "gs://$GCS_BUCKET/$RUNTIME_PREFIX/db/init.sql" --quiet
gcloud storage cp "$ROOT/db/migrations/"*.sql "gs://$GCS_BUCKET/$RUNTIME_PREFIX/db/" --quiet
deploy_db_init_job
"${G[@]}" run jobs execute db-init --region "$GCP_REGION" --wait
say "database ready: $SQL_CONN / $DB_NAME"
