#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
COMPOSE=(docker compose -f "$ROOT/docker-compose.yml")
DB="${MIGRATION_TARGET_DB:-shipment}"
MIGRATION_DIR="$ROOT/db/migrations"

psql() {
  "${COMPOSE[@]}" exec -T db psql -X -q -v ON_ERROR_STOP=1 -U migrator -d "$DB" "$@"
}

query() {
  psql -Atc "$1"
}

if ! "${COMPOSE[@]}" ps --status running --services | grep -qx db; then
  echo "Database service is not running; start it with docker compose up -d db." >&2
  exit 1
fi

files=("$MIGRATION_DIR"/*.sql)
if [[ ! -e "${files[0]}" ]]; then
  echo "No migration files found in $MIGRATION_DIR" >&2
  exit 1
fi

psql -c '
CREATE TABLE IF NOT EXISTS public.schema_migrations (
  file_name text PRIMARY KEY,
  checksum text NOT NULL,
  applied_at timestamptz NOT NULL DEFAULT now()
);'

has_core_schema="$(query "SELECT to_regclass('public.containers') IS NOT NULL AND to_regclass('public.audit_log') IS NOT NULL AND to_regclass('public.chat_proposals') IS NOT NULL")"
record_count="$(query 'SELECT count(*) FROM public.schema_migrations')"
if [[ "$has_core_schema" == "t" && "$record_count" == "0" ]]; then
  for baseline in 0001_init.sql 0002_org_jobs_core.sql 0003_charges_rates.sql 0004_events_workflow.sql 0005_documents.sql 0006_finance.sql 0007_audit_chat.sql; do
    file="$MIGRATION_DIR/$baseline"
    [[ -f "$file" ]] || { echo "Required baseline file missing: $baseline" >&2; exit 1; }
    checksum="$(sha256sum "$file" | awk '{print $1}')"
    psql -c "INSERT INTO public.schema_migrations (file_name, checksum) VALUES ('$baseline', '$checksum') ON CONFLICT (file_name) DO NOTHING;"
  done

  has_0008_grants="$(query "
    SELECT
      has_column_privilege('app_user', 'chat_proposals', 'status', 'UPDATE')
      AND has_column_privilege('app_user', 'chat_proposals', 'decided_by', 'UPDATE')
      AND has_column_privilege('app_user', 'chat_proposals', 'decided_at', 'UPDATE')
      AND has_column_privilege('app_user', 'chat_proposals', 'result', 'UPDATE')
      AND has_column_privilege('app_user', 'chat_proposals', 'error', 'UPDATE')
      AND has_table_privilege('app_user', 'reminders', 'INSERT')
      AND has_function_privilege('app_user', 'reminder_condition_active(uuid,uuid,text,timestamp with time zone)', 'EXECUTE')
      AND has_function_privilege('app_user', 'reminder_condition_active_documents(uuid,uuid,text,timestamp with time zone)', 'EXECUTE')
      AND has_function_privilege('app_user', 'reminder_condition_active_base(uuid,uuid,text,timestamp with time zone)', 'EXECUTE')
      AND has_function_privilege('app_user', 'evaluate_reminders_documents(uuid,timestamp with time zone)', 'EXECUTE')
      AND has_function_privilege('app_user', 'evaluate_reminders_base(uuid,timestamp with time zone)', 'EXECUTE')
  ")"
  if [[ "$has_0008_grants" == "t" ]]; then
    file="$MIGRATION_DIR/0008_chat_proposal_permissions.sql"
    checksum="$(sha256sum "$file" | awk '{print $1}')"
    psql -c "INSERT INTO public.schema_migrations (file_name, checksum) VALUES ('0008_chat_proposal_permissions.sql', '$checksum') ON CONFLICT (file_name) DO NOTHING;"
    echo "Baselined 0001-0008 (0008 grants already present)."
  else
    echo "Baselined 0001-0007 after required schema checks; 0008 grants are missing."
  fi
elif [[ "$has_core_schema" != "t" && "$record_count" == "0" ]]; then
  echo "No migrated schema found; applying migrations from the beginning."
fi

applied=0
for file in "${files[@]}"; do
  name="$(basename "$file")"
  checksum="$(sha256sum "$file" | awk '{print $1}')"
  recorded="$(query "SELECT checksum FROM public.schema_migrations WHERE file_name = '$name'")"
  if [[ -n "$recorded" ]]; then
    if [[ "$recorded" != "$checksum" ]]; then
      echo "Recorded migration checksum differs from $name; refusing to continue." >&2
      exit 1
    fi
    echo "Already applied: $name"
    continue
  fi

  echo "Applying: $name"
  psql < "$file"
  psql -c "INSERT INTO public.schema_migrations (file_name, checksum) VALUES ('$name', '$checksum');"
  applied=$((applied + 1))
done

echo "Migrations applied this run: $applied"
