-- Legacy upgrade assertions: run after 0002 and 0002_legacy_00_fixture.sql.
DO $$ BEGIN
  IF (SELECT count(*) FROM jobs WHERE org_id = 'eeeeeeee-0000-0000-0000-000000000005') <> 2 THEN
    RAISE EXCEPTION 'FAILED: legacy job count changed';
  END IF;
  IF EXISTS (SELECT 1 FROM jobs WHERE job_number NOT IN ('LEGACY-1', 'LEGACY-2')) THEN
    RAISE EXCEPTION 'FAILED: legacy job number changed';
  END IF;
  IF EXISTS (SELECT 1 FROM jobs WHERE client_id <> 'eeeeeeee-2222-0000-0000-000000000005') THEN
    RAISE EXCEPTION 'FAILED: legacy client link changed';
  END IF;
  IF (SELECT operational_status FROM jobs WHERE job_number = 'LEGACY-1') <> 'new'
     OR (SELECT financial_status FROM jobs WHERE job_number = 'LEGACY-1') <> 'not_invoiced'
    OR (SELECT operational_status FROM jobs WHERE job_number = 'LEGACY-2') <> 'delivered'
     OR (SELECT financial_status FROM jobs WHERE job_number = 'LEGACY-2') <> 'invoiced' THEN
    RAISE EXCEPTION 'FAILED: legacy statuses mapped incorrectly';
  END IF;
  RAISE NOTICE 'ok: legacy jobs, numbers, clients, and statuses preserved';
END $$;
