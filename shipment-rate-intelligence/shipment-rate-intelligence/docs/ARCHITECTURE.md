# Architecture

## Shape of the system

One deployable backend (a modular monolith), one worker process, one Postgres database, one Redis, one React frontend. Two microservices would cost a duo far more than they would give back at pilot scale; the module boundaries below keep the option open.

```mermaid
flowchart LR
  subgraph Client
    UI[React web app\nresponsive + chat widget]
  end
  subgraph Backend[FastAPI backend]
    AUTH[auth]
    PARTIES[parties]
    JOBS[jobs]
    RATES[rates + fx]
    MS[milestones]
    CHAT[chatbot]
    INV[invoicing]
    ANA[analytics]
    LOOK[lookup]
  end
  W[Worker\noutbox, PDFs, FX refresh, analytics refresh]
  PG[(PostgreSQL\noperational schema + analytics schema)]
  R[(Redis\ncache, rate limits, queue)]
  LLM[LLM provider]
  FX[FX rate API]
  FS[(PDF storage\nlocal / S3-compatible)]

  UI -->|HTTPS + JWT| Backend
  Backend --> PG
  Backend --> R
  CHAT --> LLM
  RATES --> FX
  W --> PG
  W --> R
  W --> FS
  INV --> FS
```

## Backend modules

| Module | Owns |
|---|---|
| auth | users, login, signed session cookies, role checks |
| parties | clients, carriers, shippers, consignees |
| jobs | job record, job number, status transitions |
| rates | append-only buying/selling rates, FX locking |
| milestones | milestone catalogue, recorded milestones, "what is missing" calculation |
| chatbot | chat sessions, LLM provider interface, tool registry |
| invoicing | invoice snapshot, numbering, PDF rendering |
| analytics | analytics schema, aggregation queries |
| lookup | read-only composition of a job's full lifecycle |
| shared | db session + tenant context, errors, pagination, config, logging, event outbox |

Folder layout (created from Phase 2 on):

```
backend/app/
  main.py
  shared/            db.py  tenancy.py  errors.py  pagination.py  config.py  outbox.py  logging.py
  modules/<name>/    router.py  service.py  repository.py  schemas.py  events.py
  worker/            main.py  handlers/
backend/tests/       unit/  integration/  load/
```

## Layering rules

1. `router` only parses the request and calls a `service`. No SQL, no business rules.
2. `service` holds business rules and owns the transaction.
3. `repository` is the only place that writes SQL for its module.
4. A module never imports another module's repository. It calls the other module's `service`, or reacts to its events.
5. Cross-module reactions go through the outbox: the service writes an event row in the same transaction as the change; the worker delivers it to handlers.

## Request flow

1. Middleware assigns a request id, logs in JSON, applies rate limits (Redis).
2. The signed session cookie is verified, and `org_id`, `user_id`, and `role` are read from its claims.
3. A DB transaction starts and runs `SET LOCAL app.org_id = '<uuid>'`. From here Postgres RLS filters every query to that tenant, even if application code forgets a `WHERE`.
4. The service does its work, writes audit rows and outbox events in the same transaction, commits.
5. Response goes out. Any slow follow-up work (PDF, analytics refresh, cache invalidation) happens in the worker.

## Adding a feature without editing old code

| You want to add | You do |
|---|---|
| a new table or column | a new numbered migration, additive only (no destructive change to released tables) |
| a new module | new folder under `modules/`, register its router in `main.py`, subscribe to events it needs |
| a new milestone | insert a row in `milestone_types`; chatbot checklist and completion logic pick it up |
| a new charge (THC, BAF, ...) | use a new `charge_code` on `rates`; margin and invoice lines already sum per charge |
| a new chatbot ability | register a tool in the tool registry; nothing else changes |
| a new analytics view | new migration in the `analytics` schema plus a new endpoint |
| a new channel (WhatsApp) | new adapter that calls the same chat service |
| a new LLM provider | new class implementing the provider interface |

## Caching

Redis is a speed layer, never the source of truth. Keys are prefixed with the org id.

| What | TTL | Invalidated by |
|---|---|---|
| job lookup by number | 60 s | `job.*`, `rate.*`, `milestone.*`, `invoice.*` events |
| dashboard aggregates | 5 min | analytics refresh event |
| FX quote | 15 min | expiry |

If Redis is down the API keeps working, only slower.

## FX handling

1. Quote comes from the FX API and is stored in `exchange_rates`.
2. When a rate is saved, the rate in force at that moment is copied onto the `rates` row (`fx_rate`, `fx_source`, `fx_fetched_at`). It never changes afterwards.
3. If the FX API fails, the last stored quote under 24 hours old is used and marked `stale_cache`. If there is none, the request fails with `fx_unavailable`, and an owner can enter a manual rate (`fx_source = manual`, audited).
4. Saving a job never depends on FX. Only saving a rate in a foreign currency does.

## Failure behaviour

| What breaks | What happens |
|---|---|
| FX API | see above; jobs, milestones, lookup unaffected |
| LLM provider | chatbot falls back to fixed questions and a deterministic date parser; data entry keeps working |
| Redis | no caching, rate limiting falls back to per-process limits |
| Worker | outbox rows wait; PDFs show `pdf_status = pending`; nothing is lost |
| PDF render fails | `pdf_status = failed`, invoice record stays valid, retry from the worker or an owner button |
| Duplicate request (client retry) | `Idempotency-Key` returns the original response |
| Two people edit one job | second write gets `409 version_conflict` |

## Scaling path

Stateless API containers behind a load balancer; PgBouncer in front of Postgres; keyset pagination everywhere (no `OFFSET`); `audit_log` partitioned monthly; indexes lead with `org_id`; analytics reads come from the `analytics` schema, never from live joins over operational tables; a read replica can take dashboard traffic later with no code change beyond a second connection string.
