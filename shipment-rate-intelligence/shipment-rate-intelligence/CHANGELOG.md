# Changelog

## Phase 4, Step 3

- Added charge confirmation and invoice eligibility feedback, preventing confirmed sell charges from being invoiced twice.
- Enabled single-currency foreign invoices using each charge's locked exchange rate for the saved invoice FX equivalent.
- Added USD invoice PDF coverage and clear validation for mixed currencies and unlocked rates.

## Phase 4, Step 2

- Added tenant-scoped invoice company settings and connected them to the generated invoice PDF.
- Added settings form and an issued-invoice PDF download button on job pages.

## Phase 2B, Step 4b

- Added document versioning/forwarding, invoice creation and payments, supplier bills and payments, reminder actions, and read-only job history to the job page.
- Validation: `npm run build` passed; TypeScript check and Vite production build completed (34 modules transformed).

## Phase 2B, Step 5

- Replaced client/settings placeholders with client list/add/edit and organization settings for job prefix, base currency, exchange rates, and owner-only manual rate entry.
- Added responsive empty states and three Vitest checks for API errors and exact decimal-string money formatting.
- Validation: frontend build passed (35 modules), Vitest **3 passed**, backend **14 passed, 0 failed**, DB suite **72 pass notices, 0 failures/errors**.

## Phase 2B, Step 0

- Added `/auth/me`, tenant-scoped parties list/create/update, duplicate-name warnings, and `/lookups`.
- Added migration `0009_phase2b_frontend_support.sql` for party notes/types and all-active-organization reminder evaluation.
- Job detail now exposes reminder-based `next_actions`; manual exchange-rate entry is restricted to owners.
- Added API coverage for Phase 2B endpoints and booking 551, multicurrency charges, manual FX lock, profit strings, two invoices, partial payments, overpayment prevention, immutability, and tenant isolation.

## Phase 2B, Step 1

- Added a pinned React, TypeScript, Vite, and React Router frontend with same-origin `/api` proxying.
- Added accessible sign-in, `/auth/me` session restoration, protected navigation, user name/role display, and logout.
- Added responsive workspace shell and Dashboard, Jobs, Clients, and Settings navigation placeholders.

## Phase 2B, Step 2

- Added six dashboard KPI cards, severity-highlighted attention items, job table with incomplete-profit warnings, and overdue/reminder data views.
- Added reminder Done, 24-hour Snooze, and Dismiss actions with success/error feedback.
- Extended `/dashboard` response with unpaginated metric counts, client names, attention reasons, and job status/route fields.
- Added exact decimal-string money formatting without binary floating-point conversion.

## Phase 2B, Step 3

- Added searchable jobs with booking/BL/container/client lookup, operational and financial filters, and offset pagination.
- Added status, ETA, exact-money profit/outstanding display and explicit incomplete-profit warnings.
- Added new-job form with client picker, quick client creation, direction/mode, route, POL/POD, and optional legacy booking ID.
- Added base currency to job search responses for correctly labeled money.

## Phase 2B, Step 4a

- Replaced the job detail placeholder with an overview, statuses, route, references, outstanding balances, and owner-only profit presentation.
- Added a newest-first shipment timeline with event creation and correction, container creation/number updates, and voyage/ETA entry.
- Added buy/sell charge tables, exact decimal-string amounts, incomplete-profit and missing-rate warnings, rate locking, and confirmed void actions.
- Added responsive layout and loading, empty, validation, success, and error states.

## Phase 2A, Step 5

- Added isolated backend test runners for Git Bash and PowerShell; each applies all migrations to a scratch database, runs pytest, and removes the database.
- Added `scripts/migrate.sh` with schema-verified baselining, migration checksums, fail-fast application, and no-op reruns.
- Added migration `0008_chat_proposal_permissions.sql` to narrowly grant proposal state updates and reminder evaluator helper permissions.
- Updated local setup, backup safety, endpoint inventory, and Phase 2A handoff documentation.
- Enabled development-only `/docs` and `/openapi.json`; authenticated business routes remain protected.
- Validation: backend pytest **11 passed, 0 failed** in both runners; DB suite **72 pass notices, 0 failures/errors**.
- Migration runner scratch-copy check: first run baselined 0001-0007 and applied 0008; second run applied 0 migrations. Main `shipment` already had the 0008 grants and was baselined without reapplying migrations.

## Phase 2A, Step 4b

- Added tenant-scoped metadata-only document versioning and forwarding, invoice and supplier-bill workflows, payment/balance handling, reminders, and chat-proposal endpoints.
- Added reminder evaluation background task (disabled by default), payment conflict handling, and idempotent proposal confirmation.

## Phase 2A, Step 4a

- Added audited, tenant-scoped job, reference, container, voyage, event/correction, charge, and manual exchange-rate write endpoints.
- Added optimistic version checks, transactional idempotency for create requests, outbox records, Decimal validation, and clear conflict/validation responses.

## Phase 2A, Step 3

- Added authenticated dashboard, tenant-scoped job search, and complete job-detail read endpoints.
- Added bounded limit/offset pagination, trigram-backed contains search, and Decimal-to-string JSON serialization.

## Phase 1R, Step 6

- Added migration `db/migrations/0007_audit_chat.sql` with audit triggers for all business tables, changed-field capture, reasons, and the `job_history` view.
- Added confirm-before-save `chat_proposals` with whitelisted actions, idempotent confirmation, rejection, expiry, tenant isolation, and least-privilege grants.
- Real test result: 69 pass notices and 0 failures/errors from `scripts/test-db.ps1`.

## Phase 1R, Step 5

- Added migration `db/migrations/0006_finance.sql` for multiple invoices per job, supplier bills, partial payments, locked payment FX, and outstanding-balance views.
- Preserved legacy invoices during upgrade, while issued invoices remain immutable and corrections use voiding/new revisions.
- Added explicit `sync_job_financial_status`, overdue finance reminders, and tenant-isolated finance tables.
- Updated legacy schema checks for the intended multi-invoice behavior.
- Real test result: 62 pass notices and 0 failures/errors from `scripts/test-db.ps1`.

## Phase 1R, Step 4

- Added migration `db/migrations/0005_documents.sql` for configurable document types, job documents, immutable file metadata versions, and append-only forwarding records.
- Added `job_missing_documents` for direction-specific required documents, including draft-only and unforwarded-final cases.
- Extended reminder seeding and evaluation with `document_missing`, `draft_not_approved`, and `final_not_forwarded`.
- Real test result: 55 pass notices and 0 failures/errors from `scripts/test-db.ps1`.

## Phase 1R, Steps 2-3

- Added migration `db/migrations/0003_charges_rates.sql` for organization charge types, buy/sell job charges, locked FX rates, append-only charge revisions, and the `job_profit` view.
- Added migration `db/migrations/0004_events_workflow.sql` for append-only shipment events, correction-aware current events, deterministic reminders, and the `job_attention` view.
- Preserved legacy milestones by migrating them to `shipment_events`; `job_milestones` remains for compatibility.
- Real test result: 48 pass notices and 0 failures/errors from `scripts/test-db.ps1`. Both scratch databases were dropped by the runner.

## Phase 1R, Step 1

- Added migration `db/migrations/0002_org_jobs_core.sql` for organization settings, configurable yearly job numbers, job references, split job statuses, containers, and voyages.
- Added Phase 1R checks, legacy upgrade fixtures, concurrency testing, and the PowerShell database test runner.
- Updated the data model and README database commands for host port 5433.
- Fixed Phase 1R assumptions: organization-owned job prefix and timezone, nullable legacy fields, unique legacy booking IDs, restricted child deletes, corrected invoiced mapping, and seed-function privileges.
- Real test result: 32 pass notices and 0 failures/errors from `scripts/test-db.ps1`. Both scratch databases were dropped.
