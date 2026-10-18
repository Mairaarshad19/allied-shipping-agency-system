# Shipment Lifecycle and Rate Intelligence System

One place for a freight forwarder's rates, shipment milestones, invoices and margin analytics, keyed by job number. Multi-tenant from the start so it can be sold to more than one forwarder.

Status: Phase 1 of 8 (design and foundation) complete. See `docs/HANDOFF.md` for the current state and `docs/ROADMAP.md` for the plan.

## What it does

- Job and rate management with full rate history (rates are never overwritten)
- Chatbot that asks only for the milestones still missing on a job
- Invoice PDFs generated from stored data, with the exchange rate locked
- Margin and rate dashboard for the owner
- Job lookup: job number in, complete lifecycle out

## Stack

FastAPI (Python 3.12), PostgreSQL 16, Redis, React + TypeScript, ReportLab, an LLM provider behind an interface. Reasons are in `docs/DECISIONS.md`.

## Run the database locally

```bash
cp .env.example .env
docker compose up -d
psql postgresql://migrator:change_me@localhost:5433/shipment -f db/migrations/0001_init.sql
psql postgresql://migrator:change_me@localhost:5433/shipment -f db/dev-setup.sql
```

Check the schema on a scratch database (not your real one, it inserts test rows):

```bash
createdb -U migrator -h localhost shipment_test
psql -v ON_ERROR_STOP=1 postgresql://migrator:change_me@localhost:5433/shipment_test -f db/migrations/0001_init.sql
psql -v ON_ERROR_STOP=1 postgresql://migrator:change_me@localhost:5433/shipment_test -f db/tests/schema_checks.sql
```

## Run the backend locally

The API is available at `http://localhost:8001` (host binding: `127.0.0.1:8001`).
Set `CORS_ORIGINS` in `.env` to the frontend's origin, not the API URL; for the
local frontend this defaults to `http://localhost:5173`.

```bash
docker compose up -d --build backend
```

## Repository layout

```
db/            migrations, schema checks, dev setup
docs/          architecture, data model, API contract, chatbot design, security, decisions, roadmap, handoff
backend/       FastAPI app (Phase 2 onward)
frontend/      React app (Phase 7)
```

## Data handling

Real rates, client names and contacts never go in this repository. Use placeholder data in anything committed; real data lives in a private database configured through `.env`.
