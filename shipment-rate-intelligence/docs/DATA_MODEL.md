# Data model

Source of truth: `db/migrations/0001_init.sql`. Checked by `db/tests/schema_checks.sql`.

```mermaid
erDiagram
  organizations ||--o{ users : has
  organizations ||--o{ parties : has
  organizations ||--o{ jobs : has
  organizations ||--o{ milestone_types : defines
  parties ||--o{ jobs : "client / carrier"
  jobs ||--o{ job_parties : "shipper, consignee..."
  jobs ||--o{ rates : "append-only"
  jobs ||--o{ job_milestones : has
  milestone_types ||--o{ job_milestones : typed
  jobs ||--o{ invoices : "one live at a time"
  invoices ||--o{ invoice_lines : has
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

**Invoices are frozen.** On issue, the job, parties and rates are copied into `snapshot` (jsonb). A trigger blocks changes to numbers, totals and snapshot. Only PDF fields and voiding can change. Only one non-void invoice per job. Invoices are never deleted; to correct one, void it and issue a new one. Invoice numbers come from `next_counter` inside the same transaction, so a rollback leaves no gap.

**Milestones are data.** `milestone_types` holds the catalogue per tenant (code, order, required or not, chatbot or system, question wording, applicable modes). "Missing fields for a job" is a query: required, active, applicable types with no row in `job_milestones`.

**Job status**

```
open -> complete -> ready_to_bill -> invoiced
  \        \                          |
   +--------+--> cancelled            +-- (invoice voided) --> ready_to_bill
```

- `open -> complete`: automatic, when every required chatbot-collected milestone exists.
- `complete -> ready_to_bill`: user action; requires a current selling rate.
- `ready_to_bill -> invoiced`: automatic on invoice issue (also records the `INVOICED` system milestone).
- `cancelled`: owner only, from `open` or `complete`.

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
