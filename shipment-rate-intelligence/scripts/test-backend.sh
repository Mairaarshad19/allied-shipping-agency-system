#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
COMPOSE=(docker compose -f "$ROOT/docker-compose.yml")
STAMP="$(date +%Y%m%d%H%M%S)_$$"
DB="shipment_backend_test_${STAMP}"
MIGRATION_URL="postgresql://migrator:change_me@db:5432/${DB}"
APP_URL="postgresql://app_user:change_me@db:5432/${DB}"
PASSED=0
FAILED=0

cleanup() {
  "${COMPOSE[@]}" exec -T db psql -U migrator -d postgres -v ON_ERROR_STOP=1 \
    -c "DROP DATABASE IF EXISTS \"$DB\"" >/dev/null || true
}
trap cleanup EXIT

fail() {
  echo "PASS: $PASSED"
  echo "FAILED: $((FAILED + 1))"
  exit 1
}

"${COMPOSE[@]}" exec -T db psql -U migrator -d postgres -v ON_ERROR_STOP=1 \
  -c "CREATE DATABASE \"$DB\"" || fail

for migration in "$ROOT"/db/migrations/*.sql; do
  echo "Applying $(basename "$migration")"
  "${COMPOSE[@]}" exec -T db psql -U migrator -d "$DB" -v ON_ERROR_STOP=1 < "$migration" || fail
done

"${COMPOSE[@]}" exec -T db psql -U migrator -d "$DB" -v ON_ERROR_STOP=1 \
  < "$ROOT/db/dev-setup.sql" || fail

set +e
PYTEST_ARGS=()
if (($# == 0)); then
  PYTEST_ARGS=(backend/tests)
else
  for argument in "$@"; do
    case "$argument" in
      tests/*) PYTEST_ARGS+=("backend/$argument") ;;
      *) PYTEST_ARGS+=("$argument") ;;
    esac
  done
fi
OUTPUT="$("${COMPOSE[@]}" run --rm -T \
  -e DATABASE_URL="$APP_URL" \
  -e DATABASE_MIGRATION_URL="$MIGRATION_URL" \
  backend pytest -q "${PYTEST_ARGS[@]}" 2>&1)"
STATUS=$?
set -e
printf '%s\n' "$OUTPUT"
if [[ "$OUTPUT" =~ ([0-9]+)\ passed ]]; then PASSED="${BASH_REMATCH[1]}"; fi
if [[ "$OUTPUT" =~ ([0-9]+)\ failed ]]; then FAILED="${BASH_REMATCH[1]}"; fi
if [[ "$STATUS" -ne 0 ]]; then
  if (( FAILED == 0 )); then FAILED=1; fi
  echo "PASS: $PASSED"
  echo "FAILED: $FAILED"
  exit "$STATUS"
fi
echo "PASS: $PASSED"
echo "FAILED: $FAILED"
(( FAILED == 0 ))
