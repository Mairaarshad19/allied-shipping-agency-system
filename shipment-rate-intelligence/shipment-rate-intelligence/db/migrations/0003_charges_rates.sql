-- 0003_charges_rates.sql
-- Charge lines, locked FX, append-only charge history, and profit reporting.

BEGIN;

CREATE TABLE charge_types (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id      uuid NOT NULL,
  code        text NOT NULL CHECK (code ~ '^[A-Z0-9_]{2,30}$'),
  name        text NOT NULL CHECK (length(btrim(name)) > 0),
  is_active   boolean NOT NULL DEFAULT true,
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id),
  UNIQUE (org_id, code),
  FOREIGN KEY (org_id) REFERENCES organizations(id)
);
CREATE INDEX charge_types_active_idx ON charge_types (org_id, is_active, code);
CREATE TRIGGER charge_types_updated BEFORE UPDATE ON charge_types
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE OR REPLACE FUNCTION seed_default_charge_types(p_org uuid) RETURNS void AS $$
  INSERT INTO charge_types (org_id, code, name) VALUES
    (p_org, 'OCEAN_FREIGHT', 'Ocean Freight'),
    (p_org, 'THC', 'THC'),
    (p_org, 'DOCUMENTATION', 'Documentation'),
    (p_org, 'DETENTION', 'Detention'),
    (p_org, 'TRUCKING', 'Trucking'),
    (p_org, 'CUSTOMS', 'Customs'),
    (p_org, 'OTHER', 'Other')
  ON CONFLICT (org_id, code) DO NOTHING;
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public;
REVOKE EXECUTE ON FUNCTION seed_default_charge_types(uuid) FROM PUBLIC;

SELECT seed_default_charge_types(id) FROM organizations;

CREATE TABLE job_charges (
  id                       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id                   uuid NOT NULL,
  job_id                  uuid NOT NULL,
  charge_type_id          uuid NOT NULL,
  side                    text NOT NULL CHECK (side IN ('buy', 'sell')),
  party_id                uuid,
  description             text,
  quantity                numeric(18,4) NOT NULL CHECK (quantity > 0),
  unit_amount             numeric(18,4) NOT NULL CHECK (unit_amount >= 0),
  amount                  numeric(18,2) NOT NULL,
  currency                char(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  tax_amount              numeric(18,2) NOT NULL DEFAULT 0 CHECK (tax_amount >= 0),
  exchange_rate_to_base   numeric(18,8),
  rate_locked_at          timestamptz,
  amount_base             numeric(18,2),
  status                  text NOT NULL DEFAULT 'estimate' CHECK (status IN ('estimate', 'confirmed', 'void')),
  container_id            uuid,
  voyage_id               uuid,
  notes                   text,
  version                 int NOT NULL DEFAULT 1,
  created_by              uuid,
  created_at              timestamptz NOT NULL DEFAULT now(),
  updated_at              timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id),
  CHECK (amount = round(quantity * unit_amount, 2)),
  CHECK (exchange_rate_to_base IS NULL OR exchange_rate_to_base > 0),
  CHECK (amount_base IS NULL OR exchange_rate_to_base IS NOT NULL),
  FOREIGN KEY (org_id, job_id) REFERENCES jobs (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, charge_type_id) REFERENCES charge_types (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, party_id) REFERENCES parties (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, container_id) REFERENCES containers (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, voyage_id) REFERENCES voyages (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, created_by) REFERENCES users (org_id, id)
);
CREATE INDEX job_charges_job_idx ON job_charges (org_id, job_id, status);
CREATE INDEX job_charges_party_idx ON job_charges (org_id, party_id);
CREATE INDEX job_charges_rate_missing_idx ON job_charges (org_id, job_id)
  WHERE status <> 'void' AND exchange_rate_to_base IS NULL;
CREATE TRIGGER job_charges_updated BEFORE UPDATE ON job_charges
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE OR REPLACE FUNCTION job_charges_set_base_amount() RETURNS trigger AS $$
DECLARE
  base_currency_code char(3);
BEGIN
  SELECT base_currency INTO base_currency_code FROM organizations WHERE id = NEW.org_id;
  IF NEW.currency = base_currency_code THEN
    NEW.exchange_rate_to_base := 1;
    NEW.rate_locked_at := coalesce(NEW.rate_locked_at, now());
  END IF;

  IF NEW.exchange_rate_to_base IS NULL THEN
    IF NEW.amount_base IS NOT NULL THEN
      RAISE EXCEPTION 'amount_base requires an exchange rate';
    END IF;
  ELSE
    NEW.amount_base := round(NEW.amount * NEW.exchange_rate_to_base, 2);
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER job_charges_base_amount BEFORE INSERT OR UPDATE ON job_charges
  FOR EACH ROW EXECUTE FUNCTION job_charges_set_base_amount();

CREATE TABLE job_charge_revisions (
  id                    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  org_id                uuid NOT NULL,
  charge_id             uuid NOT NULL,
  old_amount            numeric(18,2),
  new_amount            numeric(18,2) NOT NULL,
  old_currency          char(3),
  new_currency          char(3) NOT NULL,
  old_exchange_rate     numeric(18,8),
  new_exchange_rate     numeric(18,8),
  old_status            text,
  new_status            text NOT NULL,
  changed_by            uuid,
  reason                text,
  created_at            timestamptz NOT NULL DEFAULT now(),
  updated_at            timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (org_id, charge_id) REFERENCES job_charges (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, changed_by) REFERENCES users (org_id, id)
);
CREATE INDEX job_charge_revisions_charge_idx ON job_charge_revisions (org_id, charge_id, created_at DESC);
CREATE TRIGGER job_charge_revisions_updated BEFORE UPDATE ON job_charge_revisions
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE OR REPLACE FUNCTION record_job_charge_revision() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'INSERT'
     OR NEW.amount IS DISTINCT FROM OLD.amount
     OR NEW.currency IS DISTINCT FROM OLD.currency
     OR NEW.exchange_rate_to_base IS DISTINCT FROM OLD.exchange_rate_to_base
     OR NEW.status IS DISTINCT FROM OLD.status THEN
    INSERT INTO job_charge_revisions (
      org_id, charge_id, old_amount, new_amount, old_currency, new_currency,
      old_exchange_rate, new_exchange_rate, old_status, new_status, changed_by, reason
    ) VALUES (
      NEW.org_id, NEW.id,
      CASE WHEN TG_OP = 'UPDATE' THEN OLD.amount END, NEW.amount,
      CASE WHEN TG_OP = 'UPDATE' THEN OLD.currency END, NEW.currency,
      CASE WHEN TG_OP = 'UPDATE' THEN OLD.exchange_rate_to_base END, NEW.exchange_rate_to_base,
      CASE WHEN TG_OP = 'UPDATE' THEN OLD.status END, NEW.status,
      nullif(current_setting('app.user_id', true), '')::uuid,
      nullif(current_setting('app.change_reason', true), '')
    );
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER job_charges_revision AFTER INSERT OR UPDATE ON job_charges
  FOR EACH ROW EXECUTE FUNCTION record_job_charge_revision();

CREATE OR REPLACE FUNCTION lock_charge_exchange_rate(
  p_charge_id uuid,
  p_as_of timestamptz DEFAULT now()
) RETURNS boolean AS $$
DECLARE
  charge_org uuid;
  charge_currency char(3);
  base_currency_code char(3);
  selected_rate numeric(18,8);
BEGIN
  SELECT c.org_id, c.currency, o.base_currency
    INTO charge_org, charge_currency, base_currency_code
    FROM job_charges c
    JOIN organizations o ON o.id = c.org_id
   WHERE c.id = p_charge_id;

  IF charge_org IS NULL THEN
    RETURN false;
  END IF;
  IF nullif(current_setting('app.org_id', true), '')::uuid IS DISTINCT FROM charge_org THEN
    RAISE EXCEPTION 'charge does not belong to the current organization';
  END IF;

  IF charge_currency = base_currency_code THEN
    selected_rate := 1;
  ELSE
    SELECT er.rate INTO selected_rate
      FROM exchange_rates er
     WHERE er.base = base_currency_code
       AND er.quote = charge_currency
       AND er.fetched_at <= p_as_of
     ORDER BY er.fetched_at DESC, er.id DESC
     LIMIT 1;
  END IF;

  IF selected_rate IS NULL THEN
    RETURN false;
  END IF;

  UPDATE job_charges
     SET exchange_rate_to_base = selected_rate,
         rate_locked_at = now()
   WHERE id = p_charge_id;
  RETURN true;
END $$ LANGUAGE plpgsql SECURITY INVOKER SET search_path = public;
REVOKE EXECUTE ON FUNCTION lock_charge_exchange_rate(uuid, timestamptz) FROM PUBLIC;

CREATE VIEW job_profit WITH (security_invoker = true) AS
WITH base_totals AS (
  SELECT
    j.org_id,
    j.id AS job_id,
    count(c.id) FILTER (WHERE c.status <> 'void' AND c.exchange_rate_to_base IS NULL) AS charges_missing_rate,
    coalesce(sum(c.amount_base) FILTER (WHERE c.status <> 'void' AND c.side = 'buy'), 0)::numeric(18,2) AS buy_total_base,
    coalesce(sum(c.amount_base) FILTER (WHERE c.status <> 'void' AND c.side = 'sell'), 0)::numeric(18,2) AS sell_total_base,
    coalesce(sum(c.amount_base) FILTER (WHERE c.status = 'estimate' AND c.side = 'buy'), 0)::numeric(18,2) AS buy_estimate_base,
    coalesce(sum(c.amount_base) FILTER (WHERE c.status = 'estimate' AND c.side = 'sell'), 0)::numeric(18,2) AS sell_estimate_base,
    coalesce(sum(c.amount_base) FILTER (WHERE c.status = 'confirmed' AND c.side = 'buy'), 0)::numeric(18,2) AS buy_confirmed_base,
    coalesce(sum(c.amount_base) FILTER (WHERE c.status = 'confirmed' AND c.side = 'sell'), 0)::numeric(18,2) AS sell_confirmed_base
  FROM jobs j
  LEFT JOIN job_charges c ON c.org_id = j.org_id AND c.job_id = j.id
  GROUP BY j.org_id, j.id
), currency_totals AS (
  SELECT org_id, job_id,
         jsonb_object_agg(currency, jsonb_build_object('buy', buy_amount, 'sell', sell_amount)) AS totals_by_currency
    FROM (
      SELECT org_id, job_id, currency,
             coalesce(sum(amount) FILTER (WHERE side = 'buy' AND status <> 'void'), 0) AS buy_amount,
             coalesce(sum(amount) FILTER (WHERE side = 'sell' AND status <> 'void'), 0) AS sell_amount
        FROM job_charges
       GROUP BY org_id, job_id, currency
    ) amounts
   GROUP BY org_id, job_id
)
SELECT b.org_id,
       b.job_id,
       b.buy_total_base,
       b.sell_total_base,
       (b.sell_total_base - b.buy_total_base)::numeric(18,2) AS profit_base,
       CASE WHEN b.sell_total_base = 0 THEN NULL
            ELSE round((b.sell_total_base - b.buy_total_base) * 100 / b.sell_total_base, 2) END AS margin_pct,
       b.buy_estimate_base,
       b.sell_estimate_base,
       b.buy_confirmed_base,
       b.sell_confirmed_base,
       (b.sell_confirmed_base - b.buy_confirmed_base)::numeric(18,2) AS confirmed_profit_base,
       b.charges_missing_rate,
       (b.charges_missing_rate > 0) AS profit_incomplete,
       coalesce(ct.totals_by_currency, '{}'::jsonb) AS totals_by_currency
  FROM base_totals b
  LEFT JOIN currency_totals ct ON ct.org_id = b.org_id AND ct.job_id = b.job_id;

ALTER TABLE charge_types ENABLE ROW LEVEL SECURITY;
ALTER TABLE charge_types FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON charge_types
  USING (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
  WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
ALTER TABLE job_charges ENABLE ROW LEVEL SECURITY;
ALTER TABLE job_charges FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON job_charges
  USING (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
  WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
ALTER TABLE job_charge_revisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE job_charge_revisions FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON job_charge_revisions
  USING (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
  WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);

GRANT SELECT ON charge_types, job_charges, job_charge_revisions, job_profit TO app_user;
GRANT INSERT, UPDATE ON job_charges TO app_user;
GRANT INSERT ON job_charge_revisions TO app_user;
GRANT EXECUTE ON FUNCTION lock_charge_exchange_rate(uuid, timestamptz) TO app_user;

COMMIT;
