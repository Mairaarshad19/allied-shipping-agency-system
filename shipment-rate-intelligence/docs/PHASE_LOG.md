# Phase Log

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
