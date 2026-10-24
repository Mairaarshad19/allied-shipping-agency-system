# API contract (v1)

Agreed contract between backend and frontend. Phase 2 turns this into Pydantic schemas first; FastAPI then publishes the OpenAPI file, which becomes the binding version. If they ever disagree, fix the code, then update this file in the same commit.

## Conventions

- Base path `/api/v1`. JSON only. HTTPS only outside local dev.
- Auth: an HttpOnly, SameSite=Lax session cookie. Everything except `/health` and `/auth/login` requires a valid cookie.
- IDs are UUIDs. Job numbers like `JOB-000123` are human labels, unique per organization.
- Money is a string with 4 decimals (`"1250.0000"`) plus a 3-letter currency code. Timestamps are ISO 8601 UTC.
- Lists use keyset pagination: `?limit=50&cursor=<opaque>` returns `{ "items": [...], "next_cursor": "..." | null }`. `limit` max 200.
- `POST` that creates something accepts `Idempotency-Key` (8 to 128 chars). Same key + same body returns the first response; same key + different body returns `409 idempotency_conflict`.
- `PATCH` on a job requires `If-Match: <version>`; stale version returns `409 version_conflict`.
- Every response carries `X-Request-Id`.

## Errors

Always this shape (RFC 9457), never a stack trace:

```json
{
  "type": "about:blank",
  "title": "Validation failed",
  "status": 422,
  "code": "validation_error",
  "detail": "One or more fields are invalid.",
  "request_id": "b1c2...",
  "errors": [{ "field": "selling.amount", "message": "must be 0 or greater" }]
}
```

| status | code | when |
|---|---|---|
| 400 | `bad_request` | malformed JSON, bad cursor |
| 401 | `unauthorized` | missing, expired or invalid token |
| 403 | `forbidden` | role not allowed |
| 404 | `not_found` | also used when the record belongs to another tenant |
| 409 | `version_conflict`, `idempotency_conflict`, `invalid_state` | stale write, key reuse, illegal status change |
| 422 | `validation_error`, `fx_unavailable` | bad field values; no usable FX rate |
| 429 | `rate_limited` | includes `Retry-After` |
| 503 | `dependency_unavailable` | a hard dependency is down |

## Endpoints

Roles: **S** = staff and owner, **O** = owner only.

### Auth
| Method | Path | Role | Notes |
|---|---|---|---|
| POST | `/auth/login` | public | `{email, password}` -> `{status: "ok"}` and sets the session cookie; failures always return the same message |
| GET | `/auth/me` | S | current user's `{name, role}` |
| POST | `/auth/logout` | S | expires the session cookie |

### Users and settings
| Method | Path | Role |
|---|---|---|
| POST, GET | `/users` | O |
| PATCH | `/users/{id}` | O (role, active flag, password reset) |
| GET, POST, PATCH | `/milestone-types` | GET: S, write: O |

### Parties
| Method | Path | Role | Notes |
|---|---|---|---|
| POST | `/parties` | S | name, types[], phone, email, notes; duplicate names return a clear 409 warning |
| GET | `/parties` | S | `?q=` fuzzy name search, `?type=`, pagination |
| PATCH | `/parties/{id}` | S | update name, types, phone, email, or notes |
| DELETE | `/parties/{id}` | O | soft delete; blocked if it has open jobs |

### Lookups
| Method | Path | Role | Notes |
|---|---|---|---|
| GET | `/lookups` | S | charge/document/event types, reminder rules, base currency, job prefix, latest exchange rates |

### Jobs
| Method | Path | Role | Notes |
|---|---|---|---|
| GET | `/dashboard` | S | active jobs, attention, reminders, missing documents, finance, overdue invoices, and profit; `limit` max 100, `offset` |
| POST | `/jobs` | S | `{client_id, carrier_id?, mode, origin, destination, incoterm?, cargo_description?, client_reference?, parties?[]}` -> job with generated `job_number`. Optionally takes `buying` and `selling` rate objects so a job can be quoted in one call |
| GET | `/jobs` | S | filters: `status`, `financial_status`, `client_id`, `q` (job number, legacy booking ID, BL number, container number, or client name); `limit` max 100, `offset` |
| GET | `/jobs/{id}` | S | complete job page: references, containers, voyages, timeline, charges/profit, documents, finance, reminders, and history |
| PATCH | `/jobs/{id}` | S | route/status/notes; body `version` required, stale version returns `409` |
| POST | `/jobs/{id}/references` | S | creates a job reference; requires `Idempotency-Key` |
| POST | `/jobs/{id}/containers` | S | creates a container; container number may be added later |
| PATCH | `/containers/{id}` | S | updates container number or notes |
| POST | `/jobs/{id}/voyages` | S | creates a voyage; requires `Idempotency-Key` |
| POST | `/jobs/{id}/events` | S | records an event at its supplied occurrence time; requires `Idempotency-Key` |
| POST | `/events/{id}/correct` | S | appends a correction event; original event remains immutable |
| POST | `/jobs/{id}/charges` | S | creates a buy/sell charge; requires `Idempotency-Key` |
| PATCH | `/charges/{id}` | S | updates an uninvoiced charge with version check |
| POST | `/charges/{id}/void` | S | voids an uninvoiced charge |
| POST | `/charges/{id}/lock-rate` | S | locks stored FX; missing rate returns `409` |
| POST | `/exchange-rates` | S | records a manual FX rate; requires `Idempotency-Key` |
| PATCH | `/jobs/{id}` | S | `If-Match` required; not allowed once invoiced |
| POST | `/jobs/{id}/ready-to-bill` | S | needs status `complete` and a current selling rate |
| POST | `/jobs/{id}/cancel` | O | `{reason}` |

### Rates
| Method | Path | Role | Notes |
|---|---|---|---|
| POST | `/jobs/{id}/rates` | S | `{rate_type, charge_code?, amount, currency, reason?, fx_rate?}`; `fx_rate` (manual) is owner-only. Appends a revision |
| GET | `/jobs/{id}/rates` | S | full history, newest first |
| GET | `/jobs/{id}/rates/current` | S | latest revision per type and charge, with margin in base currency (margin fields: O) |
| GET | `/fx/quote?from=USD&to=PKR` | S | preview before saving; returns rate, source, age |

### Milestones
| Method | Path | Role | Notes |
|---|---|---|---|
| GET | `/jobs/{id}/milestones` | S | `{recorded: [...], missing: [{code, name, question_hint}], is_complete}` |
| PUT | `/jobs/{id}/milestones/{code}` | S | `{occurred_at, notes?}`; manual path, same rules as the chatbot; overwriting writes an audit row |

### Chatbot
| Method | Path | Role | Notes |
|---|---|---|---|
| POST | `/chat/sessions` | S | `{job_number?}` |
| POST | `/chat/sessions/{id}/messages` | S | `{text}` -> `{reply, job: {job_number, missing[], is_complete}, saved: [{code, occurred_at}]}` |
| GET | `/chat/sessions/{id}` | S | message history |

### Invoices
| Method | Path | Role | Notes |
|---|---|---|---|
| POST | `/jobs/{id}/invoice` | S | job must be `ready_to_bill`; body optional `{currency?, due_in_days?}`; idempotent; returns the invoice with `pdf_status` |
| GET | `/invoices/{id}` | S | |
| GET | `/invoices/{id}/pdf` | S | 200 PDF, or 409 `invoice_pdf_pending` |
| POST | `/invoices/{id}/void` | O | `{reason}`; job returns to `ready_to_bill` |

### Lookup
| Method | Path | Role | Notes |
|---|---|---|---|
| GET | `/jobs/by-number/{job_number}` | S | one call: job, parties, rate history, milestones (recorded + missing), invoice status. Cached 60 s. Margin fields only for owners |

### Analytics (owner only)
| Method | Path | Notes |
|---|---|---|
| GET | `/analytics/margin-trend` | `group_by=client\|lane\|carrier`, `interval=week\|month`, `from`, `to`, optional filter id |
| GET | `/analytics/rate-shifts` | `client_id` or `lane`, `rate_type`, `from`, `to` |
| GET | `/analytics/client-ranking` | `order=best\|worst`, `from`, `to`, `limit` |
| GET | `/analytics/milestone-delays` | `from_milestone`, `to_milestone`, `from`, `to`; avg, median, p90 |
| GET | `/analytics/summary` | headline numbers for the dashboard top row |

### Health
| Method | Path | Notes |
|---|---|---|
| GET | `/health` | process is up; public |

## Role visibility

| Data | staff | owner |
|---|---|---|
| jobs, parties, milestones, chatbot, lookup, invoices | yes | yes |
| enter and view rates | yes | yes |
| computed margin, analytics, user management, void, cancel, manual FX | no | yes |

Whether staff should see buying rates at all is an open question for the pilot business (see HANDOFF.md). The model supports hiding them with a role check in one place.
