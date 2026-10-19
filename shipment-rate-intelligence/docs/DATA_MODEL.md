# Data model

Source of truth: `db/migrations/0001_init.sql` through `db/migrations/0008_chat_proposal_permissions.sql`. Checked by the SQL files in `db/tests/`.

```mermaid
erDiagram
  organizations ||--o{ users : has
  organizations ||--o{ org_settings : configures
  organizations ||--o{ parties : has
  organizations ||--o{ jobs : has
  organizations ||--o{ milestone_types : defines
  parties ||--o{ jobs : "client / carrier"
  jobs ||--o{ job_parties : "shipper, consignee..."
  jobs ||--o{ job_references : identifies
  jobs ||--o{ containers : contains
  jobs ||--o{ voyages : travels
  parties ||--o{ voyages : carries
  jobs ||--o{ rates : "append-only"
  jobs ||--o{ job_charges : "buy / sell"
  charge_types ||--o{ job_charges : defines
  job_charges ||--o{ job_charge_revisions : revises
  jobs ||--o{ job_milestones : has
  milestone_types ||--o{ job_milestones : typed
  jobs ||--o{ shipment_events : records
  event_types ||--o{ shipment_events : defines
  jobs ||--o{ reminders : "needs attention"
  jobs ||--o{ documents : requires
  document_types ||--o{ documents : defines
  documents ||--o{ document_versions : revises
  document_versions ||--o{ document_forwards : forwards
  jobs ||--o{ invoices : "many revisions"
  invoices ||--o{ invoice_lines : has
  jobs ||--o{ supplier_bills : incurs
  supplier_bills ||--o{ supplier_bill_lines : has
  invoices ||--o{ payments_received : receives
  supplier_bills ||--o{ payments_made : pays
  jobs ||--o{ chat_proposals : proposes
  users ||--o{ chat_sessions : opens
  jobs ||--o{ chat_sessions : "about"
  chat_sessions ||--o{ chat_messages : has
```

Also: `refresh_tokens`, `org_counters`, `audit_log` (partitioned), `outbox_events`, `idempotency_keys`, `exchange_rates` (shared, not tenant data).

## Rules that matter

**Money.** `NUMERIC(18,4)` in the database, `Decimal` in Python, strings in JSON. Never float.

**Time.** `timestamptz`, stored in UTC. Each organization has a timezone used only to interpret what people type ("yesterday 3pm") and to display.

**Tenancy.** Every tenant table carries `org_id` and an RLS policy. Foreign keys are composite `(org_id, id)`, so a job cannot point at another tenant's party even through a bug. The app connects as `app_user`, which is not the table owner, so RLS always applies.

**Rates are append-only.** Changing a rate inserts a new row; a trigger assigns `revision` (serialised per job, tested with 30 parallel inserts) and blocks UPDATE and DELETE. Grants also withhold UPDATE/DELETE from `app_user`. The view `current_rates` returns the latest revision per job, rate type and charge code.

**FX lock.** Each rate row stores the currency, the organization's base currency, the rate used, where it came from and when. `amount_base` is a generated column. Same-currency rows must be rate 1 / `identity`.

**Margin** = sum of current selling `amount_base` minus sum of current buying `amount_base`, in the organization's base currency (view `job_margin`).

**Charges and FX.** `charge_types` is configurable per organization. `job_charges` records buy and sell amounts, tax, party, and optional container/voyage links. A charge in the organization's base currency locks at rate `1`; other currencies remain without a base amount until `lock_charge_exchange_rate` finds a rate in `exchange_rates`. Changes are recorded in `job_charge_revisions`. The `job_profit` view reports current confirmed charges and separates rows with missing FX.

**Shipment events.** `shipment_events` is append-only. A correction is a new event pointing to `corrects_event_id`; `current_events` hides the corrected predecessor without deleting history. Existing `job_milestones` are retained for compatibility and were migrated into events.

**Reminders.** `reminder_rules` stores tenant-configurable rule parameters. `evaluate_reminders` creates at most one open reminder per organization, job, and rule condition, and marks a previously active reminder done when the condition is no longer true. `job_attention` exposes open-reminder counts and highest severity for dashboards.

**Documents.** `document_types` is configurable per organization and marks required documents independently for import and export. `documents` identifies one document type for a job. `document_versions` stores file metadata only; every revision is a new immutable file record with an automatically assigned version number. A final version supersedes earlier versions, and `document_forwards` records each recipient and channel without allowing updates or deletes. `job_missing_documents` reports required types with no usable version or with a final version that has never been forwarded.

**Finance.** A job can have many invoices. Invoice numbers use the organization's `job_prefix`, `invoice_prefix`, timezone, and counter. Issued invoice amounts and snapshots are immutable; corrections require voiding and issuing a new revision. Supplier bills and partial payments are append-only where money movement is concerned. Payment FX is locked at recording time; missing rates leave `amount_base` null rather than guessing. Balance views report receivables and payables, and `sync_job_financial_status` explicitly updates the job's financial status.

**Audit and chatbot proposals.** Business-table changes write append-only rows to `audit_log`, including before/after JSON, changed fields, actor, timestamp, and `app.change_reason`. `job_history` combines shipment events and audit records. `chat_proposals` is a confirmation boundary: the chatbot never writes business data directly, and only whitelisted, validated proposals can be applied.

**Invoices are frozen.** On issue, the job, parties and rates are copied into `snapshot` (jsonb). A trigger blocks changes to numbers, totals and snapshot. Only PDF fields and voiding can change. Multiple invoices per job are supported; invoices are never deleted. To correct one, void it and issue a new one. Invoice numbers come from `next_counter` inside the same transaction, so a rollback leaves no gap.

**Milestones are data.** `milestone_types` holds the catalogue per tenant (code, order, required or not, chatbot or system, question wording, applicable modes). "Missing fields for a job" is a query: required, active, applicable types with no row in `job_milestones`.

**Jobs and references.** Jobs use human-readable numbers in the form `ASA-YYYY-NNNN`. The prefix comes from the existing `organizations.job_prefix` column and the yearly counter is independent for each organization. The year uses the organization's timezone. Existing job numbers are preserved during the upgrade. Origin and destination are nullable free-text place names, with optional UN/LOCODE columns, plus POL, POD, terminal, service type, and nullable direction.

`job_references` stores legacy booking IDs, BL numbers, shipping-line booking references, CRO references, and other references. A trigram index supports search, so a legacy booking such as `551` is not lost. Each job can have many containers and voyages. Container numbers may be unknown and are validated only when supplied. Voyages keep estimated and actual departure/arrival timestamps in separate columns.

**Job status**

```
operational_status: new -> booked -> in_transit -> arrived -> delivered -> closed
financial_status: not_invoiced -> invoiced -> partly_paid -> paid
```

Both fields are configurable text values with checks for the current allowed values. `cancelled` is an operational status and `overdue` is a financial status. The old single `status` value is mapped during the migration and then removed.

**Organization settings.** `org_settings` stores JSON values per organization. Phase 1R keeps `base_currency`, `job_prefix`, and `timezone` in `organizations`, and seeds only `staff_full_access` as `true`. Lookup tables can be considered later if status values need admin-managed labels or workflows.

## Migration 0008: API permissions

Migration `0008_chat_proposal_permissions.sql` grants `app_user` only the proposal state columns needed by the existing invoker-security confirm/reject functions, reminder insertion required by the invoker evaluator, and execute permission on the reminder evaluation helper chain. Row-level security remains in force. The migration runner records this migration only after checking that these grants are present.

## Implemented API endpoints

All business endpoints other than `GET /health` and `POST /auth/login` require a valid session. In `APP_ENV=development`, `/docs` and `/openapi.json` are also exposed for local API exploration; they are disabled in other environments. API money values are serialized as decimal strings.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Health check |
| POST | `/auth/login` | Login and issue session cookie |
| POST | `/auth/logout` | Revoke session |
| GET | `/dashboard` | Operational and financial dashboard |
| GET | `/jobs` | Search and filter jobs |
| GET | `/jobs/{job_id}` | Full job detail |
| POST | `/jobs` | Create job |
| PATCH | `/jobs/{job_id}` | Optimistically update job |
| POST | `/jobs/{job_id}/references` | Add job reference |
| POST | `/jobs/{job_id}/containers` | Add container |
| PATCH | `/containers/{container_id}` | Update container |
| POST | `/jobs/{job_id}/voyages` | Add voyage |
| POST | `/jobs/{job_id}/events` | Record shipment event |
| POST | `/events/{event_id}/correct` | Append event correction |
| POST | `/jobs/{job_id}/charges` | Add buy/sell charge |
| PATCH | `/charges/{charge_id}` | Update unissued charge |
| POST | `/charges/{charge_id}/void` | Void charge |
| POST | `/charges/{charge_id}/lock-rate` | Lock charge FX rate |
| POST | `/exchange-rates` | Add manual exchange rate |
| POST | `/jobs/{job_id}/documents` | Add job document metadata |
| POST | `/documents/{document_id}/versions` | Add immutable file metadata version |
| POST | `/documents/{document_id}/forwards` | Record document forwarding |
| POST | `/jobs/{job_id}/invoices` | Create invoice from confirmed sell charges |
| POST | `/invoices/{invoice_id}/issue` | Issue draft invoice |
| POST | `/invoices/{invoice_id}/void` | Void invoice |
| POST | `/jobs/{job_id}/supplier-bills` | Create supplier bill |
| POST | `/invoices/{invoice_id}/payments` | Record client payment |
| POST | `/supplier-bills/{bill_id}/payments` | Record supplier payment |
| POST | `/reminders/{reminder_id}/snooze` | Snooze reminder |
| POST | `/reminders/{reminder_id}/done` | Complete reminder |
| POST | `/reminders/{reminder_id}/dismiss` | Dismiss reminder |
| POST | `/reminders/evaluate` | Evaluate organization reminders |
| GET | `/chat/proposals` | List proposals by status |
| POST | `/chat/proposals/{proposal_id}/confirm` | Confirm proposal |
| POST | `/chat/proposals/{proposal_id}/reject` | Reject proposal |

## Analytics layer (built in Phase 6)

A separate `analytics` schema, a small star schema fed by outbox events so dashboards never scan operational tables.

| Table | Grain |
|---|---|
| `dim_date` | one row per day |
| `dim_party` | clients and carriers |
| `dim_lane` | origin + destination + mode |
| `fact_job_margin` | one row per job, refreshed when rates or status change (selling, buying, margin, currency, dates) |
| `fact_rate_revision` | one row per rate revision (feeds "rate shift over time") |
| `fact_milestone_gap` | one row per job and consecutive milestone pair (feeds delay patterns) |

All fact tables carry `org_id` with the same RLS policy.
