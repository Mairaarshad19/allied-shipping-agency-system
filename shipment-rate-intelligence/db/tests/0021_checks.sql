DO $$
DECLARE
  v_status_check text;
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'jobs'
      AND column_name = 'container_count' AND data_type = 'integer'
  ) OR NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = 'public' AND table_name = 'jobs'
      AND column_name = 'container_size' AND data_type = 'text'
  ) THEN
    RAISE EXCEPTION 'FAILED: job container fields are missing';
  END IF;
  SELECT pg_get_constraintdef(oid) INTO v_status_check
  FROM pg_constraint
  WHERE conrelid = 'jobs'::regclass AND conname = 'jobs_operational_status_check';
  IF v_status_check IS NULL
     OR NOT (v_status_check LIKE '%new%'
       AND v_status_check LIKE '%booked%'
       AND v_status_check LIKE '%in_transit%'
       AND v_status_check LIKE '%at_port%'
       AND v_status_check LIKE '%arrived%'
       AND v_status_check LIKE '%delivered%'
       AND v_status_check LIKE '%closed%'
       AND v_status_check LIKE '%cancelled%') THEN
    RAISE EXCEPTION 'FAILED: operational status check is missing a required status';
  END IF;
  RAISE NOTICE 'ok: job container fields and at_port status are defined';

  IF NOT EXISTS (
    SELECT 1 FROM pg_class
    WHERE oid = 'job_operations'::regclass AND relrowsecurity AND relforcerowsecurity
  ) OR NOT EXISTS (
    SELECT 1 FROM pg_policies
    WHERE schemaname = 'public' AND tablename = 'job_operations'
      AND policyname = 'tenant_isolation'
  ) OR NOT has_table_privilege('app_user', 'job_operations', 'SELECT,INSERT,UPDATE,DELETE')
    OR NOT EXISTS (
      SELECT 1 FROM pg_trigger
      WHERE tgrelid = 'job_operations'::regclass AND tgname = 'job_operations_updated'
        AND NOT tgisinternal
    ) OR NOT EXISTS (
      SELECT 1 FROM pg_trigger
      WHERE tgrelid = 'job_operations'::regclass AND tgname = 'job_operations_audit'
        AND NOT tgisinternal
    ) OR NOT EXISTS (
      SELECT 1 FROM pg_constraint
      WHERE conrelid = 'job_operations'::regclass AND confrelid = 'jobs'::regclass
        AND contype = 'f' AND confdeltype = 'r'
    ) OR NOT EXISTS (
      SELECT 1 FROM pg_constraint
      WHERE conrelid = 'job_operations'::regclass AND contype = 'p'
    ) THEN
      RAISE EXCEPTION 'FAILED: job_operations RLS, grants, key, FK, or triggers are incomplete';
  END IF;
  RAISE NOTICE 'ok: job_operations has tenant RLS, app grants, and update/audit triggers';
END $$;

SET ROLE app_user;
SELECT set_config('app.org_id', 'cccccccc-0000-0000-0000-000000000003', false);
SELECT set_config('app.user_id', 'cccccccc-1111-0000-0000-000000000003', false);
SET app.change_reason = '0021 UI job checks';

DO $$
DECLARE
  v_job_id uuid;
  v_updated timestamptz;
  v_active boolean;
BEGIN
  INSERT INTO jobs (org_id, client_id, mode, origin, destination, operational_status, container_count, container_size)
  VALUES (
    current_setting('app.org_id')::uuid,
    'cccccccc-2222-0000-0000-000000000003',
    'sea', 'Karachi', 'Jebel Ali', 'at_port', 3, '40'
  )
  RETURNING id INTO v_job_id;

  INSERT INTO job_operations (org_id, job_id, bl_status)
  VALUES (current_setting('app.org_id')::uuid, v_job_id, 'draft');
  UPDATE job_operations SET bl_status = 'checking_copy' WHERE job_id = v_job_id;
  UPDATE job_operations SET updated_at = '2000-01-01' WHERE job_id = v_job_id;
  SELECT updated_at INTO v_updated FROM job_operations WHERE job_id = v_job_id;
  IF v_updated <= '2000-01-01'::timestamptz THEN
    RAISE EXCEPTION 'FAILED: job_operations updated_at trigger did not run';
  END IF;
  IF (SELECT count(*) FROM job_operations WHERE job_id = v_job_id) <> 1
     OR (SELECT gp_shared FROM job_operations WHERE job_id = v_job_id) IS DISTINCT FROM false THEN
    RAISE EXCEPTION 'FAILED: job_operations defaults or primary key are wrong';
  END IF;
  RAISE NOTICE 'ok: app_user can create and update job_operations with expected defaults';

  SELECT reminder_condition_active(
    current_setting('app.org_id')::uuid, v_job_id, 'bl_missing', now()
  ) INTO v_active;
  IF NOT v_active THEN
    RAISE EXCEPTION 'FAILED: at_port is not eligible for the in-transit BL reminder';
  END IF;
  RAISE NOTICE 'ok: at_port jobs satisfy the active BL reminder rule';

  BEGIN
    UPDATE jobs SET container_count = 1000 WHERE id = v_job_id;
    RAISE EXCEPTION 'FAILED: container_count above 999 was accepted';
  EXCEPTION WHEN check_violation THEN
    IF SQLERRM LIKE 'FAILED:%' THEN RAISE; END IF;
    RAISE NOTICE 'ok: container_count above 999 is rejected';
  END;

  BEGIN
    UPDATE jobs SET container_size = '40HC' WHERE id = v_job_id;
    RAISE EXCEPTION 'FAILED: unsupported job container_size was accepted';
  EXCEPTION WHEN check_violation THEN
    IF SQLERRM LIKE 'FAILED:%' THEN RAISE; END IF;
    RAISE NOTICE 'ok: unsupported job container_size is rejected';
  END;

  BEGIN
    UPDATE job_operations SET bank_certificate_status = 'missing' WHERE job_id = v_job_id;
    RAISE EXCEPTION 'FAILED: unsupported bank certificate status was accepted';
  EXCEPTION WHEN check_violation THEN
    IF SQLERRM LIKE 'FAILED:%' THEN RAISE; END IF;
    RAISE NOTICE 'ok: unsupported job_operations status is rejected';
  END;

  PERFORM set_config('app.org_id', 'dddddddd-0000-0000-0000-000000000004', true);
  IF (SELECT count(*) FROM job_operations WHERE job_id = v_job_id) <> 0 THEN
    RAISE EXCEPTION 'FAILED: job_operations leaked across organizations';
  END IF;
  RAISE NOTICE 'ok: job_operations rows are tenant isolated';
END $$;

RESET app.change_reason;
RESET app.user_id;
RESET app.org_id;
RESET ROLE;
