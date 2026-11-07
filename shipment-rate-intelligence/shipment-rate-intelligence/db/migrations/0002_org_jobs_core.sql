-- 0002_org_jobs_core.sql
-- Organization settings and core freight-forwarding job details.
-- This migration preserves the 0001 schema data and is applied as one transaction.

BEGIN;

-- ---------------------------------------------------------------------------
-- Organization settings
-- ---------------------------------------------------------------------------

CREATE TABLE org_settings (
  org_id       uuid NOT NULL REFERENCES organizations(id),
  key          text NOT NULL,
  value        jsonb NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  updated_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (org_id, key)
);
CREATE TRIGGER org_settings_updated BEFORE UPDATE ON org_settings
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE INDEX org_settings_key_idx ON org_settings (key);

CREATE OR REPLACE FUNCTION seed_default_org_settings(p_org uuid) RETURNS void AS $$
  UPDATE organizations SET job_prefix = 'ASA'
   WHERE id = p_org AND job_prefix = 'JOB';
  INSERT INTO org_settings (org_id, key, value) VALUES
    (p_org, 'staff_full_access', 'true'::jsonb)
  ON CONFLICT (org_id, key) DO NOTHING;
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public;
REVOKE EXECUTE ON FUNCTION seed_default_org_settings(uuid) FROM PUBLIC;

UPDATE organizations SET job_prefix = 'ASA';

INSERT INTO org_settings (org_id, key, value)
SELECT id, 'staff_full_access', 'true'::jsonb FROM organizations
ON CONFLICT (org_id, key) DO NOTHING;

-- ---------------------------------------------------------------------------
-- Jobs: business fields and split operational/financial status
-- ---------------------------------------------------------------------------

ALTER TABLE jobs DROP CONSTRAINT IF EXISTS jobs_status_check;
DROP INDEX IF EXISTS jobs_status_idx;

ALTER TABLE jobs
  ADD COLUMN origin_unlocode text,
  ADD COLUMN destination_unlocode text,
  ADD COLUMN pol text,
  ADD COLUMN pod text,
  ADD COLUMN terminal text,
  ADD COLUMN service_type text,
  ADD COLUMN direction text,
  ADD COLUMN operational_status text NOT NULL DEFAULT 'new',
  ADD COLUMN financial_status text NOT NULL DEFAULT 'not_invoiced';

ALTER TABLE jobs
  ALTER COLUMN origin DROP NOT NULL,
  ALTER COLUMN destination DROP NOT NULL,
  DROP CONSTRAINT IF EXISTS jobs_origin_check,
  DROP CONSTRAINT IF EXISTS jobs_destination_check;

UPDATE jobs
   SET operational_status = CASE status
         WHEN 'open' THEN 'new'
         WHEN 'complete' THEN 'delivered'
         WHEN 'ready_to_bill' THEN 'delivered'
         WHEN 'invoiced' THEN 'delivered'
         WHEN 'cancelled' THEN 'cancelled'
       END,
       financial_status = CASE status
         WHEN 'invoiced' THEN 'invoiced'
         ELSE 'not_invoiced'
       END;

ALTER TABLE jobs DROP COLUMN status;
ALTER TABLE jobs
  ADD CONSTRAINT jobs_direction_check
    CHECK (direction IN ('import', 'export')),
  ADD CONSTRAINT jobs_operational_status_check
    CHECK (operational_status IN ('new', 'booked', 'in_transit', 'arrived', 'delivered', 'closed', 'cancelled')),
  ADD CONSTRAINT jobs_financial_status_check
    CHECK (financial_status IN ('not_invoiced', 'invoiced', 'partly_paid', 'paid', 'overdue')),
  ADD CONSTRAINT jobs_origin_unlocode_check
    CHECK (origin_unlocode IS NULL OR origin_unlocode ~ '^[A-Z]{2}[A-Z0-9]{3}$'),
  ADD CONSTRAINT jobs_destination_unlocode_check
    CHECK (destination_unlocode IS NULL OR destination_unlocode ~ '^[A-Z]{2}[A-Z0-9]{3}$');

CREATE INDEX jobs_operational_status_idx ON jobs (org_id, operational_status) WHERE deleted_at IS NULL;
CREATE INDEX jobs_financial_status_idx ON jobs (org_id, financial_status) WHERE deleted_at IS NULL;
CREATE INDEX jobs_place_idx ON jobs (org_id, origin, destination);

CREATE OR REPLACE FUNCTION next_job_number(p_org uuid, p_created_at timestamptz) RETURNS text AS $$
DECLARE
  prefix text;
  org_timezone text;
  job_year int;
BEGIN
  SELECT job_prefix, timezone INTO prefix, org_timezone
    FROM organizations
   WHERE id = p_org;
  prefix := coalesce(nullif(btrim(prefix), ''), 'ASA');
  job_year := extract(year FROM p_created_at AT TIME ZONE coalesce(org_timezone, 'UTC'))::int;
  RETURN prefix || '-' || job_year::text || '-' ||
         lpad(next_counter(p_org, 'job_number:' || job_year::text)::text, 4, '0');
END $$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION jobs_assign_job_number() RETURNS trigger AS $$
BEGIN
  IF NEW.job_number IS NULL OR btrim(NEW.job_number) = '' THEN
    NEW.job_number := next_job_number(NEW.org_id, coalesce(NEW.created_at, now()));
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER jobs_job_number BEFORE INSERT ON jobs
  FOR EACH ROW EXECUTE FUNCTION jobs_assign_job_number();

-- ---------------------------------------------------------------------------
-- Parties and job-party roles
-- ---------------------------------------------------------------------------

ALTER TABLE parties DROP CONSTRAINT IF EXISTS parties_party_types_check;
ALTER TABLE parties ADD CONSTRAINT parties_party_types_allowed_check CHECK (
  cardinality(party_types) > 0
  AND party_types <@ ARRAY[
    'shipping_line','terminal','supplier','transporter','agent',
    'client','shipper','consignee','carrier'
  ]::text[]
);

ALTER TABLE job_parties DROP CONSTRAINT IF EXISTS job_parties_role_check;
ALTER TABLE job_parties ADD CONSTRAINT job_parties_role_allowed_check CHECK (
  role IN ('shipping_line','terminal','supplier','transporter','agent',
           'client','shipper','consignee','notify')
);

-- ---------------------------------------------------------------------------
-- Job references
-- ---------------------------------------------------------------------------

CREATE TABLE job_references (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id         uuid NOT NULL,
  job_id         uuid NOT NULL,
  reference_type text NOT NULL CHECK (reference_type IN (
                   'legacy_booking_id','bl_number','shipping_line_booking_ref','cro_ref','other')),
  reference_value text NOT NULL CHECK (length(btrim(reference_value)) > 0),
  created_at     timestamptz NOT NULL DEFAULT now(),
  updated_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id),
  FOREIGN KEY (org_id, job_id) REFERENCES jobs (org_id, id) ON DELETE RESTRICT
);
CREATE INDEX job_references_job_idx ON job_references (org_id, job_id);
CREATE INDEX job_references_type_idx ON job_references (org_id, reference_type);
CREATE INDEX job_references_value_trgm ON job_references USING gin (lower(reference_value) gin_trgm_ops);
CREATE UNIQUE INDEX job_references_legacy_booking_uq
  ON job_references (org_id, reference_value)
  WHERE reference_type = 'legacy_booking_id';
CREATE TRIGGER job_references_updated BEFORE UPDATE ON job_references
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ---------------------------------------------------------------------------
-- Containers
-- ---------------------------------------------------------------------------

CREATE TABLE containers (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id           uuid NOT NULL,
  job_id           uuid NOT NULL,
  size_type        text NOT NULL CHECK (size_type IN ('20', '40', '40HC', 'other')),
  container_number text CHECK (container_number IS NULL OR container_number ~ '^[A-Z]{4}[0-9]{7}$'),
  seal_number      text,
  is_planned       boolean NOT NULL DEFAULT true,
  notes            text,
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id),
  FOREIGN KEY (org_id, job_id) REFERENCES jobs (org_id, id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX containers_job_number_uq ON containers (org_id, job_id, container_number)
  WHERE container_number IS NOT NULL;
CREATE INDEX containers_job_idx ON containers (org_id, job_id);
CREATE INDEX containers_number_trgm ON containers USING gin (lower(container_number) gin_trgm_ops);
CREATE TRIGGER containers_updated BEFORE UPDATE ON containers
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ---------------------------------------------------------------------------
-- Voyages and legs
-- ---------------------------------------------------------------------------

CREATE TABLE voyages (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id         uuid NOT NULL,
  job_id         uuid NOT NULL,
  carrier_id     uuid,
  vessel_name    text,
  voyage_number  text,
  pol            text,
  pod            text,
  etd            timestamptz,
  eta            timestamptz,
  atd            timestamptz,
  ata            timestamptz,
  created_at     timestamptz NOT NULL DEFAULT now(),
  updated_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id),
  CHECK (etd IS NULL OR eta IS NULL OR eta >= etd),
  CHECK (atd IS NULL OR ata IS NULL OR ata >= atd),
  FOREIGN KEY (org_id, job_id) REFERENCES jobs (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, carrier_id) REFERENCES parties (org_id, id)
);
CREATE INDEX voyages_job_idx ON voyages (org_id, job_id, etd);
CREATE INDEX voyages_carrier_idx ON voyages (org_id, carrier_id);
CREATE TRIGGER voyages_updated BEFORE UPDATE ON voyages
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ---------------------------------------------------------------------------
-- RLS and grants for new tenant tables
-- ---------------------------------------------------------------------------

DO $$
DECLARE
  table_name text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY['org_settings', 'job_references', 'containers', 'voyages'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', table_name);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', table_name);
    EXECUTE format(
      'CREATE POLICY tenant_isolation ON %I
         USING (org_id = nullif(current_setting(''app.org_id'', true), '''')::uuid)
         WITH CHECK (org_id = nullif(current_setting(''app.org_id'', true), '''')::uuid)',
      table_name
    );
  END LOOP;
END $$;

GRANT SELECT, INSERT, UPDATE, DELETE ON org_settings, job_references, containers, voyages TO app_user;
GRANT EXECUTE ON FUNCTION next_job_number(uuid, timestamptz) TO app_user;

COMMIT;
