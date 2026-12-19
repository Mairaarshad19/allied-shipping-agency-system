#!/usr/bin/env bash
set -Eeuo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

read -r -s -p "Password for bi_reader: " BI_READER_PASSWORD
printf '\n'
if [[ -z "$BI_READER_PASSWORD" ]]; then
  printf 'Password cannot be empty.\n' >&2
  exit 1
fi

export BI_READER_PASSWORD
docker compose exec -T -e BI_READER_PASSWORD db sh -c \
  'exec psql -U migrator -d shipment -v ON_ERROR_STOP=1 -v "reader_password=$BI_READER_PASSWORD"' <<'SQL'
SELECT 'CREATE ROLE bi_reader' WHERE NOT EXISTS (
  SELECT 1 FROM pg_roles WHERE rolname = 'bi_reader'
) \gexec

ALTER ROLE bi_reader LOGIN PASSWORD :'reader_password'
  NOSUPERUSER NOCREATEDB NOCREATEROLE;

GRANT CONNECT ON DATABASE shipment TO bi_reader;
REVOKE ALL ON SCHEMA public FROM bi_reader;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM bi_reader;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM bi_reader;
GRANT USAGE ON SCHEMA dw TO bi_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA dw TO bi_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA dw GRANT SELECT ON TABLES TO bi_reader;

SELECT 'dw.fact_job_financials' AS table_name,
       has_table_privilege('bi_reader', 'dw.fact_job_financials', 'SELECT') AS has_select
UNION ALL
SELECT 'public.users', has_table_privilege('bi_reader', 'public.users', 'SELECT')
UNION ALL
SELECT 'public.jobs', has_table_privilege('bi_reader', 'public.jobs', 'SELECT')
UNION ALL
SELECT 'public.refresh_tokens', has_table_privilege('bi_reader', 'public.refresh_tokens', 'SELECT');
SQL

unset BI_READER_PASSWORD
