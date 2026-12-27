#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
COMPOSE=(docker compose --env-file "${PRODUCTION_ENV_FILE:-$ROOT/.env.production}" -f "$ROOT/docker-compose.production.yml")
psql_command=("${COMPOSE[@]}" exec -T db psql -X -q -v ON_ERROR_STOP=1 -U migrator -d shipment)
"${psql_command[@]}" -c 'CREATE TABLE IF NOT EXISTS schema_migrations(file_name text PRIMARY KEY, checksum text NOT NULL, applied_at timestamptz NOT NULL DEFAULT now())'
for file in "$ROOT"/db/migrations/*.sql; do
  name="$(basename "$file")"
  checksum="$(sha256sum "$file" | awk '{print $1}')"
  recorded="$("${psql_command[@]}" -Atc "SELECT checksum FROM schema_migrations WHERE file_name='$name'")"
  if [[ -n "$recorded" ]]; then
    [[ "$recorded" == "$checksum" ]] || { echo "Checksum mismatch: $name" >&2; exit 1; }
    continue
  fi
  echo "Applying $name"
  "${psql_command[@]}" < "$file"
  "${psql_command[@]}" -c "INSERT INTO schema_migrations(file_name,checksum) VALUES('$name','$checksum')"
done
