# Phase Log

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
