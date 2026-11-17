# Phase Log

## Delivery completion pass

- Added an owner-only reporting API and frontend for job margins, client ranking, amount movement by client/lane, ETA delay summaries, current balances, and margin CSV export. Profit totals exclude incomplete jobs rather than treating missing FX as zero.
- Added tenant-scoped private local document upload/download for PDF, JPEG, and PNG, capped at 20 MB with content signature checks and automatic SHA-256 metadata.
- Added a script for creating the second owner account in the existing organization and aligned the default session lifetime to 12 hours.
- Validation: Python compile check passed; TypeScript project build passed; Vite production build passed. Automated tests and the database suite were not run in this pass.
- Remaining limits are listed in `docs/HANDOFF.md` and `docs/DECISIONS.md`.

## Phase 4, Steps 2-3

- Added invoice company settings and issued-invoice PDF download on the job page.
- Added charge confirmation, invoice eligibility messaging, one-time charge invoicing, and single-currency invoices with locked FX conversion.
- Added backend and Vitest coverage for charge confirmation, duplicate invoices, foreign-currency PDF totals, mixed currencies, and missing locked rates.

## Phase 2B, Step 0

- Added authenticated `/auth/me`, tenant-scoped party search/create/update, duplicate-name conflicts, and `/lookups`.
- Added migration `0009_phase2b_frontend_support.sql`; existing migrations `0001`-`0008` and database test files are unchanged.
- Reminder evaluation now runs across organizations with active users rather than only organizations seen by one API process.
- Added reminder-derived job `next_actions` and enforced owner-only manual exchange-rate entry.
- Added integration coverage for party types, lookups, and the complete booking 551 multicurrency/invoice/payment flow.

## Phase 2B, Step 1

- Added the React + TypeScript + Vite frontend and pinned the dependency tree.
- Added an `/api` Vite proxy to the host API, session restoration via `/auth/me`, protected routes, login, workspace menu, user name/role, and logout.
- Added responsive styling and plain-language error/loading states without a UI framework, chart package, or state library.

## Phase 2B, Step 2

- Built the owner-focused dashboard with active jobs, attention, missing-document, receivable/payable, and overdue-invoice metrics.
- Added linked attention rows, reminders with Done/Snooze/Dismiss actions, and the job status/profit table.
- Extended the dashboard API to include total counts and presentation fields required by the dashboard.
- Money formatting keeps values as decimal strings and uses integer-based formatting/rounding.

## Phase 2B, Step 3

- Added job search, operational/financial status filters, page navigation, ETA, statuses, profit, and outstanding.
- Added job creation with client selection and inline client creation, route/POL/POD, direction/mode, and booking reference.
- Added organization base currency to job search rows for accurate display of money strings.

## Phase 2B, Step 4a

- Replaced the job detail placeholder with a responsive overview and sticky shipment header showing statuses, route, profit/incomplete state, and outstanding balances.
- Added newest-first event timeline with event creation and correction, containers with optional-later number entry and updates, and voyages with ETD/ETA.
- Added buy/sell charge tables, exact decimal-string display and inputs, owner-only profit presentation, missing-rate warnings, rate locking, and confirm-before-void.
- Verified with `npm run build`: TypeScript check and Vite production build passed.

## Phase 2B, Step 4b

- Added job documents and metadata versions/forwarding, invoice creation and payment recording, supplier bills and payments, reminder actions, and read-only job history.
- Verified with `npm run build`: TypeScript check passed and Vite built 34 modules.

## Phase 4, Step 2

- Added tenant-scoped invoice company settings, settings UI, and issued-invoice PDF download action.
- Invoice PDFs now use saved company details and retain the locked-rate PKR equivalent for foreign-currency invoices.

# Phase 2B, Step 5

- Replaced the Clients and Settings placeholders with client list/add/edit and read-only organization prefix/base currency plus exchange rates and owner-only manual rate entry.
- Added responsive empty states, mobile layout, and three Vitest checks for API error handling and decimal-string money formatting.
- Validation: frontend build passed (35 modules); Vitest **3 passed**; backend **14 passed, 0 failed**; DB suite **72 pass notices, 0 failures/errors**.

## Phase 2A implementation notes

- Step 3 adds `/dashboard`, `/jobs` search, and `/jobs/{id}` detail reads.
- Step 4a adds authenticated writes for jobs, references, containers, voyages, events, charges, and manual exchange rates.
- Step 4b adds documents and versions, forwarding, invoices, supplier bills, payments, reminder actions, and chat proposal routes.
- Step 5 adds scratch-database backend runners and `scripts/migrate.sh`. The migration runner checks for `containers`, `audit_log`, and `chat_proposals` before baselining 0001-0007; it detects whether 0008's grants already exist before recording or applying 0008.

### Phase 2A, Step 5 validation

- Main `shipment` database inspection: `containers`, `audit_log`, and `chat_proposals` exist; `schema_migrations` was absent. Runner verified the 0008 grants were already present, then recorded 0001-0008 without reapplying them.
- Migration runner scratch-copy check: first run baselined 0001-0007 and applied 0008; second run applied 0 migrations.
- Backend suite: **11 passed, 0 failed** in both Git Bash and PowerShell runners.
- DB suite: **72 pass notices, 0 failures/errors**.

## Phase 1R COMPLETE

| Migration | Scope |
|---|---|
| `0001_init.sql` | Database foundation, tenancy, jobs, rates, invoices, chat, audit, and reliability plumbing |
| `0002_org_jobs_core.sql` | Organization settings, job numbering, references, containers, voyages, and split statuses |
| `0003_charges_rates.sql` | Buy/sell charges, locked FX, revisions, and profit reporting |
| `0004_events_workflow.sql` | Shipment events, legacy milestone migration, reminders, and job attention |
| `0005_documents.sql` | Document types, immutable versions, forwarding, missing-document view, and reminders |
| `0006_finance.sql` | Multi-invoice finance, supplier bills, payments, balances, and overdue reminders |
| `0007_audit_chat.sql` | Full audit coverage, job history, and confirm-before-save chatbot proposals |
| `0008_chat_proposal_permissions.sql` | Least-privilege proposal state and reminder evaluation helper grants for the API |

### Final validation

- Full migration, main checks, legacy upgrade, and concurrency suite: **69 pass notices, 0 failures/errors**.
- Raw verification confirmed audit old/new values and reasons, proposal confirmation and idempotency, resulting event audit, and unknown-action rejection.

### Known gaps / next phase

Backend (FastAPI), job page, attention dashboard.

### Handoff

Phase 1R database work is complete through migration `0007`. The next implementation step is to build the FastAPI service against the migration set, beginning with tenant-aware job and attention endpoints.

## Phase 1R, Step 6: audit trail and chatbot proposals

### Changed

- Added audit trigger coverage for jobs, references, containers, voyages, charges, events, documents, finance, parties, and organization settings.
- Audit rows capture old values, new values, changed fields, actor, request context, timestamp, and `app.change_reason`.
- Added `job_history` as a combined event and audit timeline.
- Added `chat_proposals` with a whitelist of actions. The chatbot proposes changes; `apply_chat_proposal` validates and performs the real write only after confirmation.
- Added idempotent confirmation, rejection, expiry, tenant checks, RLS, and least-privilege function grants.

### Tests

- Full migrations, checks, legacy upgrade, and concurrency checks ran on fresh scratch databases.
- Real result: **69 pass notices, 0 failures/errors**.

## Phase 1R, Step 5: finance and outstanding balances

### Changed

- Added `0006_finance.sql` and removed the obsolete one-live-invoice-per-job index.
- Added organization-prefixed invoice numbering (`ASA-INV-YYYY-NNNN`), client links, invoice revisions, and legacy invoice backfill.
- Added supplier bills and bill lines with supplier uniqueness and amount calculation.
- Added append-only received and made payments, locked exchange rates, base-currency amounts, and overpayment protection.
- Added `invoice_balance`, `bill_balance`, `job_outstanding`, and `client_outstanding` views.
- Added explicit financial-status synchronization and finance reminder rules for overdue invoices, overdue bills, stale partial payments, and old drafts.
- Updated the legacy schema check to verify multiple live invoices per job, matching the new finance design.

### Tests

- Full migrations, main checks, legacy upgrade, and concurrency checks ran on fresh scratch databases.
- Raw verification confirmed 40%/60% PKR payments settle an invoice exactly, USD payment FX locks at 280 for 11,200 PKR, and a legacy invoice survives upgrade unchanged.
- Real result: **62 pass notices, 0 failures/errors**.

## Phase 1R, Step 4: documents and forwarding

### Changed

- Added `0005_documents.sql` with per-organization document types and import/export required flags.
- Added one document row per job and append-only metadata-only `document_versions`; each revision receives the next version number.
- Finalizing a version supersedes earlier versions, with one final version per document. File bytes remain outside PostgreSQL.
- Added append-only `document_forwards` and the `job_missing_documents` view.
- Added document reminder rules for missing documents, stale drafts, and final documents that have not been forwarded.
- Added seeded-document and seeded-reminder functions with public execution revoked, forced RLS, restricted deletes, timestamps, indexes, and least-privilege grants.

### Tests

- The full migration and legacy-upgrade suite ran on fresh scratch databases.
- Real result: **55 pass notices, 0 failures/errors**.
- Both scratch databases were dropped by the runner.

## Phase 1R, Steps 2-3: charges, rates, events, and reminders

### Changed

- Added `0003_charges_rates.sql` with configurable charge types and tenant-owned buy/sell `job_charges`.
- Added locked exchange-rate handling, base-currency amounts, append-only `job_charge_revisions`, and the `job_profit` view.
- Added `0004_events_workflow.sql` with configurable event types and append-only `shipment_events`.
- Added correction-aware `current_events`; legacy `job_milestones` are preserved and copied into events with their original code in notes.
- Added seeded reminder rules, idempotent `evaluate_reminders`, automatic resolution when a condition is fixed, and the `job_attention` dashboard view.
- Kept `job_milestones` for compatibility while new workflow writes use `shipment_events`.
- Applied forced RLS, composite tenant foreign keys, restricted deletes, update timestamps, indexes, and least-privilege grants for the new tables.

### Tests

- `scripts/test-db.ps1` ran all migrations and checks on fresh main and legacy-upgrade scratch databases.
- The suite also ran the 30 parallel job-number inserts.
- Real result: **48 pass notices, 0 failures/errors**.
- Both scratch databases were dropped by the runner.

## Phase 1R, Step 1: organization and jobs core

### Changed

- Added `0002_org_jobs_core.sql` without changing `0001_init.sql`.
- Added configurable `ASA-YYYY-NNNN` job numbers with per-organization yearly counters.
- Added searchable job references, containers, voyages, split operational/financial statuses, and organization settings.
- Added forced RLS, composite tenant foreign keys, update timestamps, indexes, and `app_user` grants for all new tables.
- Updated `DATA_MODEL.md` and README database commands to use host port 5433.
- Kept `base_currency`, `job_prefix`, and `timezone` in `organizations`; `org_settings` now stores only `staff_full_access`.
- Added unique legacy booking IDs, timezone-aware job years, nullable legacy job fields, `RESTRICT` child links, corrected invoiced status mapping, and migrator-only settings seeding.

### Tests

- `scripts/test-db.ps1` ran `0001` and `0002` in filename order on a fresh scratch database.
- Legacy upgrade ran on a separate database with data inserted after `0001` and checked after `0002`.
- Phase 1R checks, original schema checks, and 30 parallel job inserts ran.
- Real result: **32 pass notices, 0 failures/errors**.
- Both scratch databases were dropped by the runner.

### Defaults and open issues

- Base currency default in the existing organization column: `PKR`.
- Job prefix default in the existing organization column: `ASA`.
- Direction values: `import`, `export`.
- Operational statuses: `new`, `booked`, `in_transit`, `arrived`, `delivered`, `closed`, `cancelled`.
- Financial statuses: `not_invoiced`, `invoiced`, `partly_paid`, `paid`, `overdue`.
- Text values with checks are sufficient for now; lookup tables can be considered when statuses need admin-managed labels or workflows.
- The local Compose host port is 5433 because another project already uses 5432. The local `.env` database URLs still need to be changed to 5433 before an application is added.
