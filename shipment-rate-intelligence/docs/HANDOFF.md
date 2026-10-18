# Handoff: current state of the project

## Phase 1R database completion

Migrations `0001` through `0007` are complete and validated. The database now covers tenant-aware jobs, charges, shipment events, documents, finance, audit history, and confirm-before-save chatbot proposals.

Known gaps / next phase: backend (FastAPI), job page, attention dashboard.

Exact next step: build the tenant-aware FastAPI job lookup and attention endpoints against the completed migration set.: current state of the project

Paste this file (or the matching summary from chat) into a new Claude chat to continue. Update it at the end of every phase.

## The project in one paragraph

Shipment Lifecycle and Rate Intelligence System, a DWBI course project built as a real, sellable product for freight forwarders. It stores every job's buying and selling rates and full milestone lifecycle against one job number, has a chatbot that collects missing milestones, generates invoice PDFs, shows margin and rate analytics to the owner, and offers instant job lookup. Source brief: `Shipment_Lifecycle_Project_Brief.docx` (six acceptance probes in its Section 14).

## How we are working

- One phase per turn. Claude continues to the next phase only when the user says "next".
- After each phase Claude gives a summary a fresh chat can use, and warns before the chat limit is reached with a summary ready.
- Quality bar: reliable, secure, scalable, efficient, clean, easy to use, handles large data, new features must not require editing earlier work, built for real agency constraints.
- Keep replies concise and docs plain; confirm each stage's output before moving on.

## Stack (decided, see docs/DECISIONS.md)

FastAPI + SQLAlchemy 2 async + Alembic, PostgreSQL 16 with row level security, Redis, arq worker, ReportLab, LLM behind a provider interface, React + TypeScript + Vite + TanStack Query + Recharts.

## Phase status

| # | Phase | Status |
|---|---|---|
| 1 | Design and foundation | DONE |
| 2 | Platform core (backend skeleton, auth, tenant context) | next |
| 3 | Parties, jobs, rates, FX | |
| 4 | Milestones and chatbot | |
| 5 | Invoice engine | |
| 6 | Analytics and lookup | |
| 7 | Frontend | |
| 8 | Hardening and delivery | |

## What exists after Phase 1

- `db/migrations/0001_init.sql`: full operational schema. Tenants, users, refresh tokens, parties, jobs, job_parties, append-only rates with auto revision and locked FX, milestone catalogue and job milestones, frozen invoices and lines, chat sessions and messages, monthly-partitioned audit log, outbox, idempotency keys, exchange rates, RLS on every tenant table, least-privilege `app_user` role. Tested on PostgreSQL 16.
- `db/tests/schema_checks.sql`: 17 checks, all passing (tenant isolation, cross-tenant FK blocked, rates append-only, FX identity rule, invoice immutability, one live invoice per job, sequential counters, audit log immutable, login function). A separate test of 30 parallel rate inserts for one job gave revisions 1..30 with no collision.
- `docs/`: ARCHITECTURE, DATA_MODEL, API_CONTRACT, CHATBOT_DESIGN, SECURITY, DECISIONS, ROADMAP.
- `README.md`, `.env.example`, `.gitignore`, `docker-compose.yml` (Postgres + Redis), `db/dev-setup.sql`.
- `backend/` and `frontend/` are empty placeholders.

## Key design points a new chat must respect

1. Every request runs in a transaction that sets `app.org_id`; RLS does the tenant filtering. `org_id` comes from the JWT.
2. Rates are never updated or deleted; a change is a new revision. FX rate is locked onto each rate row. Same-currency rows use rate 1 / `identity`.
3. Margin is computed in the organization's base currency from `current_rates`.
4. Invoices are snapshots; correction means void and reissue. One live invoice per job.
5. Milestones are rows in `milestone_types`; "missing fields" is a query. The server decides completeness, the LLM only extracts and phrases.
6. Modules talk through services and outbox events, never through each other's repositories.
7. Money is Decimal / NUMERIC(18,4) / string in JSON. Keyset pagination only.
8. Roles: `staff` and `owner`. Analytics, margin, void, cancel, user management and manual FX are owner-only.

## Open questions for the pilot business (none block Phase 2)

1. Should staff be able to see buying rates, or only enter them?
2. What is the organization's base currency?
3. Are rates a single freight amount per job, or several charge lines (freight, THC, BAF...)? The schema supports lines; the first UI can start with one.
4. Is tax or VAT shown on invoices, and at what rate?
5. Does the business use exactly the six milestones (pickup, port arrival, BL issued, departure, delivery, invoiced)?
6. LLM provider and API key (Gemini or OpenAI) needed by Phase 4.
7. Where the pilot will be hosted (needed by Phase 8).

## Next step

Phase 2: backend skeleton under `backend/app/`, config and logging, async DB session that sets tenant context, Alembic wrapping `0001_init.sql`, auth (argon2id, JWT access + rotating refresh, lockout), role dependency, RFC 9457 error handler, health endpoints, Redis rate limiting, pytest harness. Gate: login works, no-token requests are rejected, and tenant A cannot read tenant B through the API.
