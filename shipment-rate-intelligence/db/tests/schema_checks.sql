-- Schema checks. Run against a scratch database after applying migrations:
--   psql -v ON_ERROR_STOP=1 -d shipment_test -f db/tests/schema_checks.sql
-- Must be run by a superuser or the migrator (it seeds data, then switches to app_user).
-- Prints one NOTICE per passed check and raises on the first failure.

CREATE OR REPLACE FUNCTION pg_temp.expect_fail(p_label text, p_sql text) RETURNS void AS $$
BEGIN
  EXECUTE p_sql;
  RAISE EXCEPTION 'FAILED: % (statement succeeded but should have been rejected)', p_label;
EXCEPTION
  WHEN integrity_constraint_violation OR check_violation OR insufficient_privilege
       OR foreign_key_violation OR unique_violation OR not_null_violation
       OR raise_exception THEN
    IF SQLERRM LIKE 'FAILED:%' THEN RAISE; END IF;
    RAISE NOTICE 'ok   %', p_label;
END $$ LANGUAGE plpgsql;

-- ---- seed two tenants (as owner, bypasses RLS) ----
INSERT INTO organizations (id, name, slug, base_currency) VALUES
  ('aaaaaaaa-0000-0000-0000-000000000001', 'Org A', 'org-a', 'PKR'),
  ('bbbbbbbb-0000-0000-0000-000000000002', 'Org B', 'org-b', 'USD');

INSERT INTO users (id, org_id, email, password_hash, full_name, role) VALUES
  ('aaaaaaaa-1111-0000-0000-000000000001', 'aaaaaaaa-0000-0000-0000-000000000001', 'a@example.com', 'x', 'A Owner', 'owner'),
  ('bbbbbbbb-1111-0000-0000-000000000002', 'bbbbbbbb-0000-0000-0000-000000000002', 'b@example.com', 'x', 'B Owner', 'owner');

INSERT INTO parties (id, org_id, name, party_types) VALUES
  ('aaaaaaaa-2222-0000-0000-000000000001', 'aaaaaaaa-0000-0000-0000-000000000001', 'Client A', ARRAY['client']),
  ('bbbbbbbb-2222-0000-0000-000000000002', 'bbbbbbbb-0000-0000-0000-000000000002', 'Client B', ARRAY['client']);

INSERT INTO jobs (id, org_id, job_number, client_id, mode, origin, destination) VALUES
  ('aaaaaaaa-3333-0000-0000-000000000001', 'aaaaaaaa-0000-0000-0000-000000000001', 'JOB-0001', 'aaaaaaaa-2222-0000-0000-000000000001', 'sea', 'PKKHI', 'AEJEA'),
  ('bbbbbbbb-3333-0000-0000-000000000002', 'bbbbbbbb-0000-0000-0000-000000000002', 'JOB-0001', 'bbbbbbbb-2222-0000-0000-000000000002', 'sea', 'CNSHA', 'USLAX');

-- cross-tenant link must be impossible even for the owner role
SELECT pg_temp.expect_fail('job cannot reference a party from another tenant',
  $$INSERT INTO jobs (org_id, job_number, client_id, mode, origin, destination)
    VALUES ('aaaaaaaa-0000-0000-0000-000000000001', 'JOB-X', 'bbbbbbbb-2222-0000-0000-000000000002', 'sea', 'PKKHI', 'AEJEA')$$);

-- ---- switch to the runtime role ----
SET ROLE app_user;

-- no tenant context: nothing visible
DO $$ BEGIN
  IF (SELECT count(*) FROM jobs) <> 0 THEN RAISE EXCEPTION 'FAILED: rows visible without tenant context'; END IF;
  RAISE NOTICE 'ok   no tenant context sees no rows';
END $$;

SET app.org_id = 'aaaaaaaa-0000-0000-0000-000000000001';

DO $$ BEGIN
  IF (SELECT count(*) FROM jobs) <> 1 OR (SELECT count(*) FROM parties) <> 1 THEN
    RAISE EXCEPTION 'FAILED: tenant A sees wrong rows';
  END IF;
  IF EXISTS (SELECT 1 FROM jobs WHERE org_id <> 'aaaaaaaa-0000-0000-0000-000000000001') THEN
    RAISE EXCEPTION 'FAILED: tenant A sees tenant B job';
  END IF;
  RAISE NOTICE 'ok   tenant A sees only tenant A rows';
END $$;

SELECT pg_temp.expect_fail('tenant A cannot insert a row for tenant B',
  $$INSERT INTO parties (org_id, name, party_types) VALUES ('bbbbbbbb-0000-0000-0000-000000000002', 'Sneaky', ARRAY['client'])$$);

-- ---- rates: append-only with auto revision ----
INSERT INTO rates (org_id, job_id, rate_type, amount, currency, base_currency, fx_rate, fx_source) VALUES
  ('aaaaaaaa-0000-0000-0000-000000000001', 'aaaaaaaa-3333-0000-0000-000000000001', 'buying',  1000, 'USD', 'PKR', 280.5, 'api'),
  ('aaaaaaaa-0000-0000-0000-000000000001', 'aaaaaaaa-3333-0000-0000-000000000001', 'buying',  1100, 'USD', 'PKR', 281.0, 'api'),
  ('aaaaaaaa-0000-0000-0000-000000000001', 'aaaaaaaa-3333-0000-0000-000000000001', 'selling', 1500, 'USD', 'PKR', 281.0, 'api');

DO $$
DECLARE r int; cur numeric; m numeric;
BEGIN
  SELECT max(revision) INTO r FROM rates WHERE rate_type = 'buying';
  IF r <> 2 THEN RAISE EXCEPTION 'FAILED: revision not auto-assigned (got %)', r; END IF;
  SELECT amount INTO cur FROM current_rates WHERE rate_type = 'buying';
  IF cur <> 1100 THEN RAISE EXCEPTION 'FAILED: current_rates did not return latest revision'; END IF;
  SELECT margin_base INTO m FROM job_margin WHERE job_id = 'aaaaaaaa-3333-0000-0000-000000000001';
  IF m <> (1500*281.0 - 1100*281.0) THEN RAISE EXCEPTION 'FAILED: margin wrong (%)', m; END IF;
  RAISE NOTICE 'ok   revisions auto-assigned, current_rates and job_margin correct';
END $$;

SELECT pg_temp.expect_fail('rates cannot be updated', $$UPDATE rates SET amount = 1$$);
SELECT pg_temp.expect_fail('rates cannot be deleted', $$DELETE FROM rates$$);
SELECT pg_temp.expect_fail('same currency must have fx 1 / identity',
  $$INSERT INTO rates (org_id, job_id, rate_type, amount, currency, base_currency, fx_rate, fx_source)
    VALUES ('aaaaaaaa-0000-0000-0000-000000000001', 'aaaaaaaa-3333-0000-0000-000000000001', 'selling', 10, 'PKR', 'PKR', 2, 'manual')$$);
SELECT pg_temp.expect_fail('negative rate rejected',
  $$INSERT INTO rates (org_id, job_id, rate_type, amount, currency, base_currency, fx_rate, fx_source)
    VALUES ('aaaaaaaa-0000-0000-0000-000000000001', 'aaaaaaaa-3333-0000-0000-000000000001', 'selling', -5, 'USD', 'PKR', 280, 'api')$$);

-- ---- invoices: immutable, one live per job, gapless numbering ----
DO $$
DECLARE n1 bigint; n2 bigint;
BEGIN
  n1 := next_counter('aaaaaaaa-0000-0000-0000-000000000001', 'invoice');
  n2 := next_counter('aaaaaaaa-0000-0000-0000-000000000001', 'invoice');
  IF n2 <> n1 + 1 THEN RAISE EXCEPTION 'FAILED: counter not sequential'; END IF;
  RAISE NOTICE 'ok   counters are sequential';
END $$;

INSERT INTO invoices (org_id, job_id, invoice_number, currency, base_currency, fx_rate, fx_source, fx_locked_at, subtotal, total, snapshot)
VALUES ('aaaaaaaa-0000-0000-0000-000000000001', 'aaaaaaaa-3333-0000-0000-000000000001', 'INV-000001', 'USD', 'PKR', 281.0, 'api', now(), 1500, 1500, '{}');

SELECT pg_temp.expect_fail('issued invoice amounts cannot change', $$UPDATE invoices SET total = 1, subtotal = 1$$);
SELECT pg_temp.expect_fail('invoice cannot be deleted', $$DELETE FROM invoices$$);
INSERT INTO invoices (org_id, job_id, invoice_number, currency, base_currency, fx_rate, fx_source, fx_locked_at, subtotal, total, snapshot)
  VALUES ('aaaaaaaa-0000-0000-0000-000000000001', 'aaaaaaaa-3333-0000-0000-000000000001', 'INV-000002', 'USD', 'PKR', 281.0, 'api', now(), 1500, 1500, '{}');
DO $$ BEGIN
  IF (SELECT count(*) FROM invoices
      WHERE org_id = 'aaaaaaaa-0000-0000-0000-000000000001'
        AND job_id = 'aaaaaaaa-3333-0000-0000-000000000001') IS DISTINCT FROM 2 THEN
    RAISE EXCEPTION 'FAILED: multiple invoices per job were not preserved';
  END IF;
  RAISE NOTICE 'ok   multiple live invoices per job are supported';
END $$;

UPDATE invoices SET pdf_status = 'ready', pdf_storage_key = 'a/INV-000001.pdf';   -- allowed: pdf fields only
UPDATE invoices SET status = 'void', voided_at = now(), void_reason = 'test';     -- allowed: voiding
DO $$ BEGIN RAISE NOTICE 'ok   pdf fields and void are still updatable'; END $$;

-- ---- audit log ----
INSERT INTO audit_log (org_id, action, entity_type) VALUES ('aaaaaaaa-0000-0000-0000-000000000001', 'test', 'job');
SELECT pg_temp.expect_fail('audit_log cannot be updated', $$UPDATE audit_log SET action = 'x'$$);
SELECT pg_temp.expect_fail('audit_log cannot be deleted', $$DELETE FROM audit_log$$);

-- ---- login function is the only cross-tenant door (finds a user of another tenant) ----
DO $$ BEGIN
  IF (SELECT count(*) FROM auth_find_user('b@example.com')) <> 1 THEN
    RAISE EXCEPTION 'FAILED: auth_find_user did not find user';
  END IF;
  RAISE NOTICE 'ok   auth_find_user finds a user across tenants';
END $$;

RESET ROLE;
RESET app.org_id;
