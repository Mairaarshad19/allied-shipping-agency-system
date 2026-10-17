-- 0001_init.sql
-- Core operational schema. Applied by the migrator role, used at runtime by app_user.
-- Conventions:
--   * every tenant table has org_id and a row level security policy on it
--   * money is NUMERIC(18,4), never float
--   * all timestamps are timestamptz (UTC)
--   * rates and audit_log are append-only (enforced by trigger and by grants)

CREATE EXTENSION IF NOT EXISTS citext;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- ---------------------------------------------------------------------------
-- Helpers
-- ---------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger AS $$
BEGIN
  NEW.updated_at := now();
  RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION forbid_mutation() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION '% on % is not allowed: table is append-only', TG_OP, TG_TABLE_NAME
    USING ERRCODE = 'integrity_constraint_violation';
END $$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------------------
-- Tenancy and auth
-- ---------------------------------------------------------------------------

CREATE TABLE organizations (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name             text NOT NULL,
  slug             text NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9-]{2,40}$'),
  base_currency    char(3) NOT NULL CHECK (base_currency ~ '^[A-Z]{3}$'),
  timezone         text NOT NULL DEFAULT 'UTC',
  job_prefix       text NOT NULL DEFAULT 'JOB' CHECK (job_prefix ~ '^[A-Z0-9]{2,8}$'),
  invoice_prefix   text NOT NULL DEFAULT 'INV' CHECK (invoice_prefix ~ '^[A-Z0-9]{2,8}$'),
  created_at       timestamptz NOT NULL DEFAULT now()
);

-- Per-tenant counters (job numbers, invoice numbers). Incremented inside the
-- caller's transaction, so a rollback leaves no gap.
CREATE TABLE org_counters (
  org_id  uuid NOT NULL REFERENCES organizations(id),
  name    text NOT NULL,
  value   bigint NOT NULL DEFAULT 0,
  PRIMARY KEY (org_id, name)
);

CREATE OR REPLACE FUNCTION next_counter(p_org uuid, p_name text) RETURNS bigint AS $$
  INSERT INTO org_counters (org_id, name, value) VALUES (p_org, p_name, 1)
  ON CONFLICT (org_id, name) DO UPDATE SET value = org_counters.value + 1
  RETURNING value;
$$ LANGUAGE sql;

CREATE TABLE users (
  id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id              uuid NOT NULL REFERENCES organizations(id),
  email               citext NOT NULL UNIQUE,
  password_hash       text NOT NULL,
  full_name           text NOT NULL,
  role                text NOT NULL CHECK (role IN ('owner', 'staff')),
  is_active           boolean NOT NULL DEFAULT true,
  failed_login_count  int NOT NULL DEFAULT 0,
  locked_until        timestamptz,
  last_login_at       timestamptz,
  created_at          timestamptz NOT NULL DEFAULT now(),
  updated_at          timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id)
);
CREATE TRIGGER users_updated BEFORE UPDATE ON users FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE refresh_tokens (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id       uuid NOT NULL REFERENCES organizations(id),
  user_id      uuid NOT NULL REFERENCES users(id),
  family_id    uuid NOT NULL,                 -- one login session; reuse of a rotated token revokes the family
  token_hash   text NOT NULL UNIQUE,          -- sha256 of the token, never the token itself
  expires_at   timestamptz NOT NULL,
  revoked_at   timestamptz,
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX refresh_tokens_user_idx ON refresh_tokens (user_id);

-- Login happens before the tenant is known, so it cannot go through RLS.
-- This function is the only door: it runs as the table owner and returns one row.
CREATE OR REPLACE FUNCTION auth_find_user(p_email citext)
RETURNS TABLE (id uuid, org_id uuid, password_hash text, role text, is_active boolean,
               locked_until timestamptz, failed_login_count int)
AS $$
  SELECT u.id, u.org_id, u.password_hash, u.role, u.is_active, u.locked_until, u.failed_login_count
  FROM users u WHERE u.email = p_email;
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public;

-- ---------------------------------------------------------------------------
-- Parties
-- ---------------------------------------------------------------------------

CREATE TABLE parties (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id       uuid NOT NULL REFERENCES organizations(id),
  name         text NOT NULL CHECK (length(btrim(name)) > 0),
  party_types  text[] NOT NULL CHECK (
                 cardinality(party_types) > 0
                 AND party_types <@ ARRAY['client','carrier','shipper','consignee','agent']::text[]),
  email        text,
  phone        text,
  address      text,
  country      char(2) CHECK (country ~ '^[A-Z]{2}$'),
  tax_id       text,
  is_active    boolean NOT NULL DEFAULT true,
  created_at   timestamptz NOT NULL DEFAULT now(),
  updated_at   timestamptz NOT NULL DEFAULT now(),
  deleted_at   timestamptz,
  UNIQUE (org_id, id)
);
CREATE UNIQUE INDEX parties_name_uq ON parties (org_id, lower(name)) WHERE deleted_at IS NULL;
CREATE INDEX parties_name_trgm ON parties USING gin (lower(name) gin_trgm_ops);
CREATE TRIGGER parties_updated BEFORE UPDATE ON parties FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ---------------------------------------------------------------------------
-- Jobs
-- ---------------------------------------------------------------------------

CREATE TABLE jobs (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id             uuid NOT NULL REFERENCES organizations(id),
  job_number         text NOT NULL,
  client_id          uuid NOT NULL,
  carrier_id         uuid,
  mode               text NOT NULL CHECK (mode IN ('sea', 'air', 'road')),
  origin             text NOT NULL CHECK (origin ~ '^[A-Z]{2}[A-Z0-9]{3}$'),       -- UN/LOCODE
  destination        text NOT NULL CHECK (destination ~ '^[A-Z]{2}[A-Z0-9]{3}$'),
  incoterm           text CHECK (incoterm IN ('EXW','FCA','FAS','FOB','CFR','CIF','CPT','CIP','DAP','DPU','DDP')),
  cargo_description  text,
  client_reference   text,
  status             text NOT NULL DEFAULT 'open'
                       CHECK (status IN ('open','complete','ready_to_bill','invoiced','cancelled')),
  version            int NOT NULL DEFAULT 1,       -- optimistic locking: updates must send the version they read
  created_by         uuid,
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now(),
  deleted_at         timestamptz,
  UNIQUE (org_id, id),
  UNIQUE (org_id, job_number),
  -- composite foreign keys make cross-tenant links impossible at the data layer
  FOREIGN KEY (org_id, client_id)  REFERENCES parties (org_id, id),
  FOREIGN KEY (org_id, carrier_id) REFERENCES parties (org_id, id),
  FOREIGN KEY (org_id, created_by) REFERENCES users (org_id, id)
);
CREATE INDEX jobs_list_idx    ON jobs (org_id, created_at DESC, id DESC) WHERE deleted_at IS NULL;
CREATE INDEX jobs_client_idx  ON jobs (org_id, client_id);
CREATE INDEX jobs_status_idx  ON jobs (org_id, status) WHERE deleted_at IS NULL;
CREATE INDEX jobs_lane_idx    ON jobs (org_id, origin, destination);
CREATE INDEX jobs_carrier_idx ON jobs (org_id, carrier_id) WHERE carrier_id IS NOT NULL;
CREATE TRIGGER jobs_updated BEFORE UPDATE ON jobs FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE job_parties (
  org_id    uuid NOT NULL,
  job_id    uuid NOT NULL,
  party_id  uuid NOT NULL,
  role      text NOT NULL CHECK (role IN ('shipper','consignee','notify','agent')),
  PRIMARY KEY (job_id, party_id, role),
  FOREIGN KEY (org_id, job_id)   REFERENCES jobs (org_id, id) ON DELETE CASCADE,
  FOREIGN KEY (org_id, party_id) REFERENCES parties (org_id, id)
);

-- ---------------------------------------------------------------------------
-- Rates: append-only. A "change" is a new revision; the latest revision is current.
-- ---------------------------------------------------------------------------

CREATE TABLE rates (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id         uuid NOT NULL,
  job_id         uuid NOT NULL,
  rate_type      text NOT NULL CHECK (rate_type IN ('buying', 'selling')),
  charge_code    text NOT NULL DEFAULT 'FREIGHT' CHECK (charge_code ~ '^[A-Z0-9_]{2,20}$'),
  revision       int  NOT NULL,                       -- assigned by trigger
  amount         numeric(18,4) NOT NULL CHECK (amount >= 0),
  currency       char(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  base_currency  char(3) NOT NULL CHECK (base_currency ~ '^[A-Z]{3}$'),
  fx_rate        numeric(18,8) NOT NULL CHECK (fx_rate > 0),  -- 1 unit of currency in base_currency, locked here
  fx_source      text NOT NULL CHECK (fx_source IN ('identity','api','stale_cache','manual')),
  fx_fetched_at  timestamptz,
  amount_base    numeric(18,4) GENERATED ALWAYS AS (round(amount * fx_rate, 4)) STORED,
  reason         text,
  created_by     uuid,
  created_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (job_id, rate_type, charge_code, revision),
  CHECK (currency <> base_currency OR (fx_rate = 1 AND fx_source = 'identity')),
  FOREIGN KEY (org_id, job_id)     REFERENCES jobs (org_id, id),
  FOREIGN KEY (org_id, created_by) REFERENCES users (org_id, id)
);
CREATE INDEX rates_lookup_idx ON rates (job_id, rate_type, charge_code, revision DESC);
CREATE INDEX rates_org_time_idx ON rates (org_id, created_at);

CREATE OR REPLACE FUNCTION rates_assign_revision() RETURNS trigger AS $$
BEGIN
  -- serialise concurrent rate writes for the same job so revisions never collide
  PERFORM pg_advisory_xact_lock(hashtextextended(NEW.job_id::text, 0));
  SELECT coalesce(max(revision), 0) + 1 INTO NEW.revision
    FROM rates
   WHERE job_id = NEW.job_id AND rate_type = NEW.rate_type AND charge_code = NEW.charge_code;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER rates_revision BEFORE INSERT ON rates FOR EACH ROW EXECUTE FUNCTION rates_assign_revision();
CREATE TRIGGER rates_append_only BEFORE UPDATE OR DELETE ON rates FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

CREATE VIEW current_rates WITH (security_invoker = true) AS
  SELECT DISTINCT ON (job_id, rate_type, charge_code) *
    FROM rates
   ORDER BY job_id, rate_type, charge_code, revision DESC;

CREATE VIEW job_margin WITH (security_invoker = true) AS
  SELECT j.org_id, j.id AS job_id,
         coalesce(sum(r.amount_base) FILTER (WHERE r.rate_type = 'selling'), 0) AS selling_base,
         coalesce(sum(r.amount_base) FILTER (WHERE r.rate_type = 'buying'),  0) AS buying_base,
         coalesce(sum(r.amount_base) FILTER (WHERE r.rate_type = 'selling'), 0)
       - coalesce(sum(r.amount_base) FILTER (WHERE r.rate_type = 'buying'),  0) AS margin_base
    FROM jobs j
    LEFT JOIN current_rates r ON r.job_id = j.id
   GROUP BY j.org_id, j.id;

-- Exchange rates are shared reference data (not tenant data), used for locking and as stale fallback.
CREATE TABLE exchange_rates (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  base        char(3) NOT NULL,
  quote       char(3) NOT NULL,
  rate        numeric(18,8) NOT NULL CHECK (rate > 0),
  source      text NOT NULL,
  fetched_at  timestamptz NOT NULL DEFAULT now(),
  CHECK (base <> quote)
);
CREATE INDEX exchange_rates_pair_idx ON exchange_rates (base, quote, fetched_at DESC);

-- ---------------------------------------------------------------------------
-- Milestones: the catalogue is data, so the chatbot checklist needs no code change
-- when a tenant adds or reorders a milestone.
-- ---------------------------------------------------------------------------

CREATE TABLE milestone_types (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id           uuid NOT NULL REFERENCES organizations(id),
  code             text NOT NULL CHECK (code ~ '^[A-Z0-9_]{2,30}$'),
  name             text NOT NULL,
  sequence         int  NOT NULL,
  is_required      boolean NOT NULL DEFAULT true,
  collected_by     text NOT NULL DEFAULT 'chatbot' CHECK (collected_by IN ('chatbot', 'system')),
  applies_to_modes text[] NOT NULL DEFAULT ARRAY['sea','air','road']::text[],
  question_hint    text,                    -- how the chatbot should phrase the question
  is_active        boolean NOT NULL DEFAULT true,
  UNIQUE (org_id, code),
  UNIQUE (org_id, id)
);

CREATE TABLE job_milestones (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id             uuid NOT NULL,
  job_id             uuid NOT NULL,
  milestone_type_id  uuid NOT NULL,
  occurred_at        timestamptz NOT NULL,
  source             text NOT NULL CHECK (source IN ('chatbot','api','system')),
  recorded_by        uuid,
  notes              text,
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now(),
  UNIQUE (job_id, milestone_type_id),       -- one value per milestone; corrections go through audit_log
  FOREIGN KEY (org_id, job_id)            REFERENCES jobs (org_id, id),
  FOREIGN KEY (org_id, milestone_type_id) REFERENCES milestone_types (org_id, id),
  FOREIGN KEY (org_id, recorded_by)       REFERENCES users (org_id, id)
);
CREATE INDEX job_milestones_type_idx ON job_milestones (org_id, milestone_type_id, occurred_at);
CREATE TRIGGER job_milestones_updated BEFORE UPDATE ON job_milestones FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- Default catalogue for a new tenant. Called once at onboarding.
CREATE OR REPLACE FUNCTION seed_default_milestones(p_org uuid) RETURNS void AS $$
  INSERT INTO milestone_types (org_id, code, name, sequence, is_required, collected_by, question_hint) VALUES
    (p_org, 'PICKUP',       'Cargo picked up',            10, true,  'chatbot', 'Has the cargo been picked up? What date and time?'),
    (p_org, 'PORT_ARRIVAL', 'Container reached port',     20, true,  'chatbot', 'Has the container reached the port? What date and time?'),
    (p_org, 'BL_ISSUED',    'Bill of Lading issued',      30, true,  'chatbot', 'Has the Bill of Lading been issued? What date and time?'),
    (p_org, 'DEPARTURE',    'Vessel departed',            40, true,  'chatbot', 'Has the shipment departed? What date and time?'),
    (p_org, 'DELIVERY',     'Delivered to consignee',     50, true,  'chatbot', 'Has the cargo been delivered? What date and time?'),
    (p_org, 'INVOICED',     'Invoice issued',             60, false, 'system',  NULL)
  ON CONFLICT (org_id, code) DO NOTHING;
$$ LANGUAGE sql;

-- ---------------------------------------------------------------------------
-- Invoices: a frozen snapshot, so later edits never change an issued invoice
-- ---------------------------------------------------------------------------

CREATE TABLE invoices (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id          uuid NOT NULL,
  job_id          uuid NOT NULL,
  invoice_number  text NOT NULL,
  status          text NOT NULL DEFAULT 'issued' CHECK (status IN ('issued', 'void')),
  currency        char(3) NOT NULL,
  base_currency   char(3) NOT NULL,
  fx_rate         numeric(18,8) NOT NULL CHECK (fx_rate > 0),   -- selling currency -> invoice currency, locked at issue
  fx_source       text NOT NULL CHECK (fx_source IN ('identity','api','stale_cache','manual')),
  fx_locked_at    timestamptz NOT NULL,
  subtotal        numeric(18,4) NOT NULL CHECK (subtotal >= 0),
  tax_total       numeric(18,4) NOT NULL DEFAULT 0 CHECK (tax_total >= 0),
  total           numeric(18,4) NOT NULL CHECK (total >= 0),
  issue_date      date NOT NULL DEFAULT current_date,
  due_date        date,
  snapshot        jsonb NOT NULL,
  pdf_status      text NOT NULL DEFAULT 'pending' CHECK (pdf_status IN ('pending','ready','failed')),
  pdf_storage_key text,
  pdf_sha256      text,
  issued_by       uuid,
  created_at      timestamptz NOT NULL DEFAULT now(),
  voided_at       timestamptz,
  void_reason     text,
  UNIQUE (org_id, id),
  UNIQUE (org_id, invoice_number),
  FOREIGN KEY (org_id, job_id)    REFERENCES jobs (org_id, id),
  FOREIGN KEY (org_id, issued_by) REFERENCES users (org_id, id),
  CHECK (total = subtotal + tax_total),
  CHECK ((status = 'void') = (voided_at IS NOT NULL))
);
CREATE UNIQUE INDEX invoices_one_live_per_job ON invoices (job_id) WHERE status = 'issued';

CREATE OR REPLACE FUNCTION invoices_protect() RETURNS trigger AS $$
BEGIN
  IF NEW.invoice_number <> OLD.invoice_number OR NEW.job_id <> OLD.job_id
     OR NEW.currency <> OLD.currency OR NEW.fx_rate <> OLD.fx_rate
     OR NEW.subtotal <> OLD.subtotal OR NEW.tax_total <> OLD.tax_total OR NEW.total <> OLD.total
     OR NEW.snapshot IS DISTINCT FROM OLD.snapshot THEN
    RAISE EXCEPTION 'issued invoice % is immutable; void it and issue a new one', OLD.invoice_number
      USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER invoices_immutable BEFORE UPDATE ON invoices FOR EACH ROW EXECUTE FUNCTION invoices_protect();
CREATE TRIGGER invoices_no_delete BEFORE DELETE ON invoices FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

CREATE TABLE invoice_lines (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id      uuid NOT NULL,
  invoice_id  uuid NOT NULL,
  line_no     int  NOT NULL,
  description text NOT NULL,
  quantity    numeric(18,4) NOT NULL DEFAULT 1 CHECK (quantity > 0),
  unit_price  numeric(18,4) NOT NULL CHECK (unit_price >= 0),
  amount      numeric(18,4) NOT NULL CHECK (amount >= 0),
  UNIQUE (invoice_id, line_no),
  FOREIGN KEY (org_id, invoice_id) REFERENCES invoices (org_id, id)
);

-- ---------------------------------------------------------------------------
-- Chatbot
-- ---------------------------------------------------------------------------

CREATE TABLE chat_sessions (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id      uuid NOT NULL,
  user_id     uuid NOT NULL,
  job_id      uuid,                           -- null until the user picks a job
  status      text NOT NULL DEFAULT 'open' CHECK (status IN ('open','closed')),
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id),
  FOREIGN KEY (org_id, user_id) REFERENCES users (org_id, id),
  FOREIGN KEY (org_id, job_id)  REFERENCES jobs (org_id, id)
);
CREATE INDEX chat_sessions_user_idx ON chat_sessions (user_id, created_at DESC);
CREATE TRIGGER chat_sessions_updated BEFORE UPDATE ON chat_sessions FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE chat_messages (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id       uuid NOT NULL,
  session_id   uuid NOT NULL,
  role         text NOT NULL CHECK (role IN ('user','assistant','tool')),
  content      text NOT NULL,
  tool_name    text,
  tool_payload jsonb,
  tokens_in    int,
  tokens_out   int,
  created_at   timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (org_id, session_id) REFERENCES chat_sessions (org_id, id) ON DELETE CASCADE
);
CREATE INDEX chat_messages_session_idx ON chat_messages (session_id, created_at);

-- ---------------------------------------------------------------------------
-- Audit log (append-only, partitioned by month because it grows fastest)
-- ---------------------------------------------------------------------------

CREATE TABLE audit_log (
  id             bigint GENERATED ALWAYS AS IDENTITY,
  org_id         uuid NOT NULL,
  actor_user_id  uuid,
  action         text NOT NULL,
  entity_type    text NOT NULL,
  entity_id      uuid,
  before_data    jsonb,
  after_data     jsonb,
  request_id     text,
  created_at     timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id, created_at)
) PARTITION BY RANGE (created_at);
CREATE INDEX audit_log_entity_idx ON audit_log (org_id, entity_type, entity_id, created_at DESC);
CREATE TRIGGER audit_log_append_only BEFORE UPDATE OR DELETE ON audit_log FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

CREATE TABLE audit_log_default PARTITION OF audit_log DEFAULT;

CREATE OR REPLACE FUNCTION ensure_audit_partitions(p_months_ahead int DEFAULT 3) RETURNS void AS $$
DECLARE
  m date;
BEGIN
  FOR i IN 0..p_months_ahead LOOP
    m := (date_trunc('month', now()) + make_interval(months => i))::date;
    EXECUTE format(
      'CREATE TABLE IF NOT EXISTS %I PARTITION OF audit_log FOR VALUES FROM (%L) TO (%L)',
      'audit_log_' || to_char(m, 'YYYY_MM'), m, (m + interval '1 month')::date);
  END LOOP;
END $$ LANGUAGE plpgsql;
SELECT ensure_audit_partitions(3);

-- ---------------------------------------------------------------------------
-- Reliability plumbing
-- ---------------------------------------------------------------------------

-- Transactional outbox: a domain event is written in the same transaction as the change,
-- then a worker delivers it. This is how modules react to each other without being edited.
CREATE TABLE outbox_events (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  org_id          uuid NOT NULL,
  event_type      text NOT NULL,                -- e.g. 'job.created', 'milestone.recorded', 'invoice.issued'
  aggregate_type  text NOT NULL,
  aggregate_id    uuid NOT NULL,
  payload         jsonb NOT NULL DEFAULT '{}',
  created_at      timestamptz NOT NULL DEFAULT now(),
  processed_at    timestamptz,
  attempts        int NOT NULL DEFAULT 0,
  last_error      text
);
CREATE INDEX outbox_pending_idx ON outbox_events (id) WHERE processed_at IS NULL;

-- Idempotency for POST: a retried request returns the stored response instead of creating a duplicate.
CREATE TABLE idempotency_keys (
  org_id           uuid NOT NULL,
  key              text NOT NULL CHECK (length(key) BETWEEN 8 AND 128),
  user_id          uuid NOT NULL,
  request_hash     text NOT NULL,
  response_status  int,
  response_body    jsonb,
  created_at       timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (org_id, key)
);
CREATE INDEX idempotency_created_idx ON idempotency_keys (created_at);

-- ---------------------------------------------------------------------------
-- Row level security: tenant isolation enforced by the database itself.
-- The API sets  SET LOCAL app.org_id = '<uuid>'  at the start of every transaction.
-- If it is unset, current_setting(...) is NULL and no row matches.
-- Table owner (migrator) is not subject to RLS; app_user is.
-- ---------------------------------------------------------------------------

DO $$
DECLARE
  t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'org_counters','users','refresh_tokens','parties','jobs','job_parties','rates',
    'milestone_types','job_milestones','invoices','invoice_lines',
    'chat_sessions','chat_messages','audit_log','outbox_events','idempotency_keys'
  ] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format(
      'CREATE POLICY tenant_isolation ON %I
         USING (org_id = nullif(current_setting(''app.org_id'', true), '''')::uuid)
         WITH CHECK (org_id = nullif(current_setting(''app.org_id'', true), '''')::uuid)', t);
  END LOOP;
END $$;

ALTER TABLE organizations ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON organizations
  USING (id = nullif(current_setting('app.org_id', true), '')::uuid);

-- ---------------------------------------------------------------------------
-- Application role: least privilege. Login and password are set by ops, not here.
-- ---------------------------------------------------------------------------

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_user') THEN
    CREATE ROLE app_user NOLOGIN;
  END IF;
END $$;

GRANT USAGE ON SCHEMA public TO app_user;
GRANT SELECT, INSERT, UPDATE, DELETE ON
  organizations, org_counters, users, refresh_tokens, parties, jobs, job_parties,
  milestone_types, job_milestones, invoice_lines, chat_sessions, chat_messages,
  outbox_events, idempotency_keys TO app_user;
GRANT SELECT, INSERT, UPDATE ON invoices TO app_user;           -- no DELETE: invoices are void, never deleted
GRANT SELECT, INSERT ON rates, audit_log TO app_user;           -- append-only
GRANT SELECT, INSERT ON exchange_rates TO app_user;
GRANT SELECT ON current_rates, job_margin TO app_user;
GRANT EXECUTE ON FUNCTION next_counter(uuid, text), auth_find_user(citext),
  seed_default_milestones(uuid) TO app_user;
-- ensure_audit_partitions needs DDL rights, so it is run by the migrator/worker role only.
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO app_user;
