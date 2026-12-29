#!/bin/bash
set -Eeuo pipefail

: "${DATABASE_MIGRATION_URL:?DATABASE_MIGRATION_URL must be set}"
: "${APP_DB_PASSWORD:?APP_DB_PASSWORD must be set}"
: "${SESSION_SECRET:?SESSION_SECRET must be set}"

connected=false
for attempt in $(seq 1 30); do
  if psql "$DATABASE_MIGRATION_URL" -X -q -v ON_ERROR_STOP=1 -c 'SELECT 1' >/dev/null 2>&1; then
    connected=true
    break
  fi
  sleep 2
done
if [[ "$connected" != true ]]; then
  psql "$DATABASE_MIGRATION_URL" -X -q -v ON_ERROR_STOP=1 -c 'SELECT 1'
  exit 1
fi

psql "$DATABASE_MIGRATION_URL" -X -q -v ON_ERROR_STOP=1 \
  --set=app_password="$APP_DB_PASSWORD" <<'SQL'
SELECT format(
  'CREATE ROLE app_user LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD %L',
  :'app_password'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_user')
\gexec
SELECT format(
  'ALTER ROLE app_user WITH LOGIN PASSWORD %L',
  :'app_password'
)
WHERE EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_user')
\gexec
SQL

restricted_role="$(psql "$DATABASE_MIGRATION_URL" -X -q -A -t -v ON_ERROR_STOP=1 \
  -c "SELECT NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolbypassrls) FROM pg_roles WHERE rolname = 'app_user'")"
if [[ "$restricted_role" != t ]]; then
  echo "The app_user database role is missing or has elevated privileges; refusing to start." >&2
  exit 1
fi

psql "$DATABASE_MIGRATION_URL" -X -q -v ON_ERROR_STOP=1 -c '
CREATE TABLE IF NOT EXISTS public.schema_migrations (
  file_name text PRIMARY KEY,
  checksum text NOT NULL,
  applied_at timestamptz NOT NULL DEFAULT now()
)'

for file in /app/db/migrations/*.sql; do
  name="$(basename "$file")"
  checksum="$(sha256sum "$file" | awk '{print $1}')"
  recorded="$(psql "$DATABASE_MIGRATION_URL" -X -q -A -t -v ON_ERROR_STOP=1 \
    -c "SELECT checksum FROM public.schema_migrations WHERE file_name = '$name'")"

  if [[ -n "$recorded" ]]; then
    if [[ "$recorded" != "$checksum" ]]; then
      echo "Recorded migration checksum differs from $name; refusing to continue." >&2
      exit 1
    fi
    continue
  fi

  echo "Applying database migration: $name"
  psql "$DATABASE_MIGRATION_URL" -X -q -v ON_ERROR_STOP=1 -f "$file"
  psql "$DATABASE_MIGRATION_URL" -X -q -v ON_ERROR_STOP=1 \
    -c "INSERT INTO public.schema_migrations (file_name, checksum) VALUES ('$name', '$checksum')"
done

export DATABASE_URL="$(
  python -c 'import os; from urllib.parse import quote, urlsplit, urlunsplit; u = urlsplit(os.environ["DATABASE_MIGRATION_URL"]); host = u.hostname or ""; host = f"[{host}]" if ":" in host else host; port = f":{u.port}" if u.port else ""; print(urlunsplit((u.scheme, "app_user:" + quote(os.environ["APP_DB_PASSWORD"], safe="") + "@" + host + port, u.path, u.query, u.fragment)))'
)"
unset DATABASE_MIGRATION_URL APP_DB_PASSWORD

exec /usr/bin/supervisord -c /etc/supervisor/conf.d/render.conf
