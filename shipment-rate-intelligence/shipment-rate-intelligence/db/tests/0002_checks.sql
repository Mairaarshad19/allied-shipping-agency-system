-- 0002 checks. Run after all migrations on a scratch database.

CREATE OR REPLACE FUNCTION pg_temp.expect_fail(p_label text, p_sql text) RETURNS void AS $$
BEGIN
  EXECUTE p_sql;
  RAISE EXCEPTION 'FAILED: % (statement succeeded but should have been rejected)', p_label;
EXCEPTION
  WHEN integrity_constraint_violation OR check_violation OR insufficient_privilege
       OR foreign_key_violation OR unique_violation OR not_null_violation
       OR raise_exception THEN
    IF SQLERRM LIKE 'FAILED:%' THEN RAISE; END IF;
    RAISE NOTICE 'ok: %', p_label;
END $$ LANGUAGE plpgsql;

INSERT INTO organizations (id, name, slug, base_currency) VALUES
  ('cccccccc-0000-0000-0000-000000000003', 'Org C', 'org-c', 'PKR'),
  ('dddddddd-0000-0000-0000-000000000004', 'Org D', 'org-d', 'PKR');
SELECT seed_default_org_settings('cccccccc-0000-0000-0000-000000000003');
SELECT seed_default_org_settings('dddddddd-0000-0000-0000-000000000004');

INSERT INTO users (id, org_id, email, password_hash, full_name, role) VALUES
  ('cccccccc-1111-0000-0000-000000000003', 'cccccccc-0000-0000-0000-000000000003', 'c-owner@example.com', 'x', 'C Owner', 'owner'),
  ('cccccccc-1111-0000-0000-000000000004', 'cccccccc-0000-0000-0000-000000000003', 'c-staff@example.com', 'x', 'C Staff', 'staff'),
  ('dddddddd-1111-0000-0000-000000000004', 'dddddddd-0000-0000-0000-000000000004', 'd-owner@example.com', 'x', 'D Owner', 'owner');

INSERT INTO parties (id, org_id, name, party_types) VALUES
  ('cccccccc-2222-0000-0000-000000000003', 'cccccccc-0000-0000-0000-000000000003', 'Client C', ARRAY['client']),
  ('cccccccc-2222-0000-0000-000000000004', 'cccccccc-0000-0000-0000-000000000003', 'Carrier C', ARRAY['shipping_line','carrier']),
  ('dddddddd-2222-0000-0000-000000000004', 'dddddddd-0000-0000-0000-000000000004', 'Client D', ARRAY['client']);

-- Job numbers use the configured prefix, reset by year, and are independent per org.
INSERT INTO jobs (id, org_id, client_id, mode, origin, destination, created_at)
VALUES ('cccccccc-3333-0000-0000-000000000003', 'cccccccc-0000-0000-0000-000000000003', 'cccccccc-2222-0000-0000-000000000003', 'sea', 'Karachi', 'Jebel Ali', '2026-01-10');
INSERT INTO jobs (id, org_id, client_id, mode, origin, destination, created_at)
VALUES ('cccccccc-3333-0000-0000-000000000004', 'cccccccc-0000-0000-0000-000000000003', 'cccccccc-2222-0000-0000-000000000003', 'sea', 'Karachi', 'Jebel Ali', '2026-02-10');
INSERT INTO jobs (id, org_id, client_id, mode, origin, destination, created_at)
VALUES ('cccccccc-3333-0000-0000-000000000005', 'cccccccc-0000-0000-0000-000000000003', 'cccccccc-2222-0000-0000-000000000003', 'sea', 'Karachi', 'Jebel Ali', '2027-01-10');
INSERT INTO jobs (id, org_id, client_id, mode, origin, destination, created_at)
VALUES ('dddddddd-3333-0000-0000-000000000004', 'dddddddd-0000-0000-0000-000000000004', 'dddddddd-2222-0000-0000-000000000004', 'sea', 'Shanghai', 'Karachi', '2026-01-10');
UPDATE organizations SET timezone = 'Asia/Karachi'
WHERE id = 'dddddddd-0000-0000-0000-000000000004';
INSERT INTO jobs (id, org_id, client_id, mode, created_at)
VALUES ('dddddddd-3333-0000-0000-000000000006', 'dddddddd-0000-0000-0000-000000000004',
  'dddddddd-2222-0000-0000-000000000004', 'sea', '2026-12-31 20:00:00+00');

DO $$ BEGIN
  IF (SELECT job_number FROM jobs WHERE id = 'cccccccc-3333-0000-0000-000000000003') <> 'ASA-2026-0001'
     OR (SELECT job_number FROM jobs WHERE id = 'cccccccc-3333-0000-0000-000000000004') <> 'ASA-2026-0002'
     OR (SELECT job_number FROM jobs WHERE id = 'cccccccc-3333-0000-0000-000000000005') <> 'ASA-2027-0001'
    OR (SELECT job_number FROM jobs WHERE id = 'dddddddd-3333-0000-0000-000000000004') <> 'ASA-2026-0001'
    OR (SELECT job_number FROM jobs WHERE id = 'dddddddd-3333-0000-0000-000000000006') <> 'ASA-2027-0001'
    OR (SELECT origin FROM jobs WHERE id = 'dddddddd-3333-0000-0000-000000000006') IS NOT NULL
    OR (SELECT destination FROM jobs WHERE id = 'dddddddd-3333-0000-0000-000000000006') IS NOT NULL
    OR (SELECT direction FROM jobs WHERE id = 'dddddddd-3333-0000-0000-000000000006') IS NOT NULL THEN
    RAISE EXCEPTION 'FAILED: job number format, yearly reset, or org isolation is wrong';
  END IF;
  RAISE NOTICE 'ok: job numbers use ASA prefix, yearly reset, and per-org counters';
END $$;

INSERT INTO job_references (org_id, job_id, reference_type, reference_value)
VALUES ('cccccccc-0000-0000-0000-000000000003', 'cccccccc-3333-0000-0000-000000000003', 'legacy_booking_id', '551');
SELECT pg_temp.expect_fail('same legacy booking ID rejected on another job', $$
  INSERT INTO job_references (org_id, job_id, reference_type, reference_value)
  VALUES ('cccccccc-0000-0000-0000-000000000003', 'cccccccc-3333-0000-0000-000000000004', 'legacy_booking_id', '551')$$);
DO $$ BEGIN
  IF (SELECT count(*) FROM job_references
      WHERE org_id = 'cccccccc-0000-0000-0000-000000000003'
        AND lower(reference_value) = '551') <> 1 THEN
    RAISE EXCEPTION 'FAILED: legacy booking reference was not searchable';
  END IF;
  RAISE NOTICE 'ok: legacy booking reference 551 is stored and searchable';
END $$;

INSERT INTO containers (org_id, job_id, size_type, container_number, is_planned)
VALUES
  ('cccccccc-0000-0000-0000-000000000003', 'cccccccc-3333-0000-0000-000000000003', '40HC', 'MSCU1234567', true),
  ('cccccccc-0000-0000-0000-000000000003', 'cccccccc-3333-0000-0000-000000000003', '20', NULL, true),
  ('cccccccc-0000-0000-0000-000000000003', 'cccccccc-3333-0000-0000-000000000003', '40', NULL, false);
SELECT pg_temp.expect_fail('invalid container number rejected', $$
  INSERT INTO containers (org_id, job_id, size_type, container_number)
  VALUES ('cccccccc-0000-0000-0000-000000000003', 'cccccccc-3333-0000-0000-000000000003', '20', 'BAD123')$$);
SELECT pg_temp.expect_fail('duplicate container number rejected per job', $$
  INSERT INTO containers (org_id, job_id, size_type, container_number)
  VALUES ('cccccccc-0000-0000-0000-000000000003', 'cccccccc-3333-0000-0000-000000000003', '20', 'MSCU1234567')$$);
DO $$ BEGIN
  IF (SELECT count(*) FROM containers WHERE job_id = 'cccccccc-3333-0000-0000-000000000003') <> 3
     OR (SELECT count(*) FROM containers WHERE job_id = 'cccccccc-3333-0000-0000-000000000003' AND container_number IS NULL) <> 2 THEN
    RAISE EXCEPTION 'FAILED: container count or nullable numbers are wrong';
  END IF;
  RAISE NOTICE 'ok: three containers are supported, including two unknown numbers';
END $$;

INSERT INTO voyages (org_id, job_id, carrier_id, vessel_name, voyage_number, pol, pod, etd, eta, atd, ata)
VALUES ('cccccccc-0000-0000-0000-000000000003', 'cccccccc-3333-0000-0000-000000000003',
        'cccccccc-2222-0000-0000-000000000004', 'MV Example', 'V001', 'PKKHI', 'AEJEA',
        '2026-02-01', '2026-02-10', '2026-02-02', '2026-02-05');
DO $$ BEGIN
  IF (SELECT eta FROM voyages WHERE job_id = 'cccccccc-3333-0000-0000-000000000003') IS NULL
     OR (SELECT ata FROM voyages WHERE job_id = 'cccccccc-3333-0000-0000-000000000003') IS NULL
     OR (SELECT ata FROM voyages WHERE job_id = 'cccccccc-3333-0000-0000-000000000003') >=
        (SELECT eta FROM voyages WHERE job_id = 'cccccccc-3333-0000-0000-000000000003') THEN
    RAISE EXCEPTION 'FAILED: ETA and ATA are not separate or ATA earlier than ETA was not preserved';
  END IF;
  RAISE NOTICE 'ok: ETA and ATA remain separate, including an ATA earlier than ETA';
END $$;

INSERT INTO jobs (id, org_id, client_id, mode, origin, destination)
VALUES ('dddddddd-3333-0000-0000-000000000005', 'dddddddd-0000-0000-0000-000000000004',
        'dddddddd-2222-0000-0000-000000000004', 'sea', 'Shanghai', 'Karachi');
INSERT INTO job_references (org_id, job_id, reference_type, reference_value)
VALUES ('dddddddd-0000-0000-0000-000000000004', 'dddddddd-3333-0000-0000-000000000005', 'other', 'ORG-D-REF');
INSERT INTO containers (org_id, job_id, size_type, container_number)
VALUES ('dddddddd-0000-0000-0000-000000000004', 'dddddddd-3333-0000-0000-000000000005', '20', NULL);
INSERT INTO voyages (org_id, job_id, vessel_name, voyage_number, pol, pod)
VALUES ('dddddddd-0000-0000-0000-000000000004', 'dddddddd-3333-0000-0000-000000000005', 'Other Vessel', 'D001', 'CNSHA', 'PKKHI');

SELECT pg_temp.expect_fail('cross-tenant party link rejected', $$
  INSERT INTO jobs (org_id, client_id, mode, origin, destination)
  VALUES ('cccccccc-0000-0000-0000-000000000003', 'dddddddd-2222-0000-0000-000000000004', 'sea', 'Karachi', 'Jebel Ali')$$);
SELECT pg_temp.expect_fail('cross-tenant job link rejected', $$
  INSERT INTO containers (org_id, job_id, size_type)
  VALUES ('cccccccc-0000-0000-0000-000000000003', 'dddddddd-3333-0000-0000-000000000004', '20')$$);
SELECT pg_temp.expect_fail('job with child records cannot be deleted', $$
  DELETE FROM jobs WHERE id = 'cccccccc-3333-0000-0000-000000000003'$$);

SET ROLE app_user;
SELECT pg_temp.expect_fail('app_user cannot execute settings seed function', $$
  SELECT seed_default_org_settings('cccccccc-0000-0000-0000-000000000003')$$);
DO $$ BEGIN
  IF (SELECT count(*) FROM job_references) <> 0
     OR (SELECT count(*) FROM containers) <> 0
     OR (SELECT count(*) FROM voyages) <> 0 THEN
    RAISE EXCEPTION 'FAILED: new tables are visible without tenant context';
  END IF;
  RAISE NOTICE 'ok: RLS hides new tables without tenant context';
END $$;
SET app.org_id = 'cccccccc-0000-0000-0000-000000000003';
DO $$ BEGIN
  IF (SELECT count(*) FROM job_references) <> 1
     OR EXISTS (SELECT 1 FROM containers WHERE org_id <> 'cccccccc-0000-0000-0000-000000000003')
     OR EXISTS (SELECT 1 FROM voyages WHERE org_id <> 'cccccccc-0000-0000-0000-000000000003') THEN
    RAISE EXCEPTION 'FAILED: tenant C sees wrong new-table rows';
  END IF;
  IF (SELECT value FROM org_settings WHERE key = 'staff_full_access') <> 'true'::jsonb THEN
    RAISE EXCEPTION 'FAILED: staff_full_access is not true';
  END IF;
  RAISE NOTICE 'ok: tenant RLS works and staff_full_access is true';
END $$;
RESET ROLE;
RESET app.org_id;
