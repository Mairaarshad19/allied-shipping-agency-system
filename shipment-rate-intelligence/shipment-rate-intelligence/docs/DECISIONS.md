# Decisions

Short records of choices that are expensive to reverse. Each says what we picked, why, and when to reconsider.

**1. FastAPI (Python) for the backend.** The brief allows Node or FastAPI. Pydantic gives strict input validation and an OpenAPI file for free, and Python is also what the data and analytics side will use. Reconsider if the team changes.

**2. Modular monolith, not microservices.** One deployable with enforced module boundaries (see ARCHITECTURE.md). Reconsider when one module needs to scale or deploy on its own.

**3. PostgreSQL with row level security for tenancy.** Isolation is enforced by the database, so one forgotten filter cannot leak another client's data. Cost: every transaction must set `app.org_id`; this lives in one shared function.

**4. Shared schema, `org_id` on every table.** Cheaper to run and migrate than schema-per-tenant. Reconsider only if a customer demands physical separation.

**5. Rates are append-only revisions.** Required by the brief and by audit needs. Enforced by trigger and grants, not by developer discipline.

**6. FX locked per row, with a stale-cache fallback.** The brief's rate lock and "degrade gracefully" rules, in one mechanism. Manual override is owner-only and audited.

**7. Milestone catalogue is data.** New milestone = new row. The chatbot and completion logic read the catalogue, so nothing is edited when a forwarder has a different process.

**8. Transactional outbox for module-to-module reactions.** Guarantees an event exists if and only if the change committed. Workers poll the outbox with `FOR UPDATE SKIP LOCKED`, so more workers can be added.

**9. Worker for slow work (arq on Redis).** PDFs, FX refresh, analytics refresh and cache invalidation never block a request. Reconsider if volume needs Celery or a managed queue.

**10. Analytics as a separate schema of fact and dimension tables.** The course is data warehousing, and dashboards must stay fast on large data. Facts are refreshed from outbox events. Operational tables are never scanned for dashboards.

**11. Invoices are snapshots.** Issued invoices cannot drift when a rate or party is edited later. Corrections are void-and-reissue.

**12. ReportLab for PDFs.** Pure Python, deterministic output, no browser dependency in the worker.

**13. UUID primary keys, human job numbers.** UUIDs cannot be guessed or enumerated; job numbers are for people.

**14. Keyset pagination.** Stable and fast at millions of rows. No `OFFSET`.

**15. SQLAlchemy 2 (async) + Alembic.** Migrations are plain SQL files wrapped by Alembic, so the SQL we tested is the SQL that runs.

**16. React + TypeScript + Vite + TanStack Query + Recharts.** Matches the brief; TanStack Query handles caching and retry on the client.
