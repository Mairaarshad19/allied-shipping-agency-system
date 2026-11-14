# Handoff

## Current state

Phase 1R migrations `0001`-`0008` and Phase 2A backend Steps 1-5 are implemented. The FastAPI service uses PostgreSQL `app_user`, tenant transaction settings, RLS, authenticated business routes, idempotent create writes, and decimal-string money serialization. Development-only OpenAPI docs are available at `/docs`; Docker binds the API to `127.0.0.1:8001`.

## Step 5 operations

- `bash scripts/migrate.sh` verifies an existing migrated schema before baselining migrations `0001`-`0007`, detects the 0008 permission grants, then applies only missing migrations.
- `bash scripts/test-backend.sh` and `scripts/test-backend.ps1` apply migrations to a scratch database, run backend pytest, and drop the scratch DB.
- `scripts/test-db.ps1` runs migration, SQL behavior, legacy upgrade, and concurrent numbering checks.
- See `README.md` for exact Git Bash setup, test, and backup commands.

## Done

- Owner reports: date-filtered margin table and CSV, complete/incomplete profit totals, client ranking, charge amount movement by client/lane, arrival timing against ETA, and current receivable/payable balances.
- Document bytes: authenticated tenant-scoped PDF/JPEG/PNG upload and download, with a 20 MB cap, signature checks and server-calculated SHA-256. Local files live in `storage/` and need to be backed up with PostgreSQL.
- Added a workspace-owner provisioning script for the second full-access member; login duration defaults to the brief's 12 hours.

- Phase 4 Steps 2-3: invoice-company settings and PDF data, issued-invoice download, charge confirmation and eligibility flow, one-time sell-charge invoicing, and locked-rate single-currency foreign invoices.
- Phase 2B Step 0: `/auth/me`, parties and lookups APIs, migration 0009, all-active-organization reminder evaluation, reminder-derived next actions, owner-only manual FX, and new API integration tests.
- Phase 2B Step 1: pinned React + TypeScript + Vite frontend, cookie-session login, `/auth/me` restoration, responsive authenticated shell, and same-origin Vite API proxy.
- Phase 2B Step 2: six-metric dashboard, attention list, reminder actions, overdue invoices and job table; dashboard API totals and display fields.
- Phase 2B Step 3: searchable/filterable/paginated jobs, exact-money/status display, new-job form, and quick client creation.
- Phase 2B Step 4a: job overview, timeline/event correction, containers, voyages/ETA, buy/sell charges, profit summary and rate locking/voiding.
- Phase 2B Step 4b: documents and forwarding, invoices/payments, supplier bills/payments, reminder actions, and read-only job history.
- Phase 2B Step 5: client list/add/edit, read-only organization prefix/base currency, exchange-rate list and owner-only manual rate entry; responsive empty states and focused frontend tests.
- Phase 1R database migrations and checks, including migration 0008 permission fix.
- Phase 2A Steps 1-2: backend skeleton, tenant context, authentication, first-user setup, rate limiting, and logout invalidation.
- Phase 2A Step 3: dashboard, job search, and job detail reads.
- Phase 2A Step 4a: job, reference, container, voyage, event, charge, and FX write routes.
- Phase 2A Step 4b: document metadata/version/forwarding, finance, payment, reminder, and chat proposal routes.
- Phase 2A Step 5: scratch test runners, migration runner, setup and data-model documentation.
- Gemini-backed chat proposals and an authenticated Assistant page with explicit confirm/reject actions.

## Remaining

- Guided milestone recording, deterministic fallback/date handling, and chat token/message budgets remain unfinished roadmap items.
- Chat proposal validation recognizes `add_charge`, `record_payment`, and `add_note`, but the database confirmation function currently applies only event, ETA, container, and reference actions. Those unsupported actions must remain unconfirmed until their audited write paths are added.
- Report period filters use job creation date; balance totals represent current outstanding balances. Analytics are read from operational finance views rather than a separately refreshed warehouse.
- Production deployment, dependency advisory review, load testing, and a restore drill are still outstanding. Do not treat the local setup as production-ready.
- Review remaining pilot decisions in `docs/DECISIONS.md` before production rollout.

## Validation

Use only the latest observed test runner output for reported totals. Never infer success from an earlier phase or from a command that was not run.

Historical Phase 2B Step 5 results: frontend build passed (35 modules), Vitest **3 passed**, backend **14 passed, 0 failed**, DB suite **72 pass notices, 0 failures/errors**.

Latest chatbot integration checks: frontend build passed (37 modules), Vitest **8 passed**, backend **31 passed, 0 failed**. Gemini HTTP behavior is covered with mocked responses; a real Gemini request requires `LLM_API_KEY`. The database suite passed **74 checks** before these chatbot-only changes; no migrations were changed.

## Next step

Phase 4 Steps 2-3 are complete. Continue with the next Phase 4 step; review remaining pilot decisions in `docs/DECISIONS.md` before production rollout.
