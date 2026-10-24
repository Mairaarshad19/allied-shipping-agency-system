# Handoff

## Current state

Phase 1R migrations `0001`-`0008` and Phase 2A backend Steps 1-5 are implemented. The FastAPI service uses PostgreSQL `app_user`, tenant transaction settings, RLS, authenticated business routes, idempotent create writes, and decimal-string money serialization. Development-only OpenAPI docs are available at `/docs`; Docker binds the API to `127.0.0.1:8001`.

## Step 5 operations

- `bash scripts/migrate.sh` verifies an existing migrated schema before baselining migrations `0001`-`0007`, detects the 0008 permission grants, then applies only missing migrations.
- `bash scripts/test-backend.sh` and `scripts/test-backend.ps1` apply migrations to a scratch database, run backend pytest, and drop the scratch DB.
- `scripts/test-db.ps1` runs migration, SQL behavior, legacy upgrade, and concurrent numbering checks.
- See `README.md` for exact Git Bash setup, test, and backup commands.

## Done

- Phase 2B Step 0: `/auth/me`, parties and lookups APIs, migration 0009, all-active-organization reminder evaluation, reminder-derived next actions, owner-only manual FX, and new API integration tests.
- Phase 2B Step 1: pinned React + TypeScript + Vite frontend, cookie-session login, `/auth/me` restoration, responsive authenticated shell, and same-origin Vite API proxy.
- Phase 2B Step 2: six-metric dashboard, attention list, reminder actions, overdue invoices and job table; dashboard API totals and display fields.
- Phase 2B Step 3: searchable/filterable/paginated jobs, exact-money/status display, new-job form, and quick client creation.
- Phase 1R database migrations and checks, including migration 0008 permission fix.
- Phase 2A Steps 1-2: backend skeleton, tenant context, authentication, first-user setup, rate limiting, and logout invalidation.
- Phase 2A Step 3: dashboard, job search, and job detail reads.
- Phase 2A Step 4a: job, reference, container, voyage, event, charge, and FX write routes.
- Phase 2A Step 4b: document metadata/version/forwarding, finance, payment, reminder, and chat proposal routes.
- Phase 2A Step 5: scratch test runners, migration runner, setup and data-model documentation.

## Remaining

- Phase 2B Steps 4-5: complete job workflows, clients/settings, focused tests, final docs and commits.
- Phase 3 chatbot integration and product behavior.
- Review remaining pilot decisions in `docs/DECISIONS.md` before production rollout.

## Validation

Use only the latest observed test runner output for reported totals. Never infer success from an earlier phase or from a command that was not run.

## Next step

Continue Phase 2B with Step 4a: implement the full job page with overview, timeline, containers, voyages, charges, and profit.
