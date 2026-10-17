# Changelog

## Phase 1R, Step 1

- Added migration `db/migrations/0002_org_jobs_core.sql` for organization settings, configurable yearly job numbers, job references, split job statuses, containers, and voyages.
- Added Phase 1R checks, legacy upgrade fixtures, concurrency testing, and the PowerShell database test runner.
- Updated the data model and README database commands for host port 5433.
- Fixed Phase 1R assumptions: organization-owned job prefix and timezone, nullable legacy fields, unique legacy booking IDs, restricted child deletes, corrected invoiced mapping, and seed-function privileges.
- Real test result: 32 pass notices and 0 failures/errors from `scripts/test-db.ps1`. Both scratch databases were dropped.
