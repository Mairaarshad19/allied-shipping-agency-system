BEGIN;

ALTER TABLE jobs
  ADD COLUMN container_count int,
  ADD CONSTRAINT jobs_container_count_check
    CHECK (container_count IS NULL OR container_count BETWEEN 1 AND 999),
  ADD COLUMN container_size text,
  ADD CONSTRAINT jobs_container_size_check
    CHECK (container_size IS NULL OR container_size IN ('20', '40')),
  DROP CONSTRAINT jobs_operational_status_check,
  ADD CONSTRAINT jobs_operational_status_check
    CHECK (operational_status IN (
      'new', 'booked', 'in_transit', 'at_port', 'arrived', 'delivered', 'closed', 'cancelled'
    ));

CREATE TABLE job_operations (
  org_id                    uuid NOT NULL,
  job_id                    uuid NOT NULL,
  bl_status                 text CHECK (bl_status IS NULL OR bl_status IN ('draft', 'checking_copy', 'bl_confirmed')),
  gp_shared                 boolean NOT NULL DEFAULT false,
  bank_certificate_status   text CHECK (bank_certificate_status IS NULL OR bank_certificate_status IN ('received', 'delivered')),
  updated_at                timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (org_id, job_id),
  FOREIGN KEY (org_id, job_id) REFERENCES jobs (org_id, id) ON DELETE RESTRICT
);

ALTER TABLE job_operations ENABLE ROW LEVEL SECURITY;
ALTER TABLE job_operations FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON job_operations
  USING (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
  WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
GRANT SELECT, INSERT, UPDATE, DELETE ON job_operations TO app_user;

CREATE TRIGGER job_operations_updated BEFORE UPDATE ON job_operations
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER job_operations_audit AFTER INSERT OR UPDATE OR DELETE ON job_operations
  FOR EACH ROW EXECUTE FUNCTION audit_business_change();

ALTER FUNCTION reminder_condition_active(uuid, uuid, text, timestamptz)
  RENAME TO reminder_condition_active_ui_base;
CREATE OR REPLACE FUNCTION reminder_condition_active(
  p_org uuid, p_job_id uuid, p_rule_code text, p_now timestamptz
) RETURNS boolean AS $$
BEGIN
  IF p_rule_code = 'bl_missing' THEN
    RETURN EXISTS (
      SELECT 1 FROM jobs j
      WHERE j.org_id = p_org AND j.id = p_job_id
        AND j.operational_status IN ('in_transit', 'at_port')
    ) AND NOT EXISTS (
      SELECT 1 FROM job_references r
      WHERE r.org_id = p_org AND r.job_id = p_job_id AND r.reference_type = 'bl_number'
    );
  END IF;
  RETURN reminder_condition_active_ui_base(p_org, p_job_id, p_rule_code, p_now);
END $$ LANGUAGE plpgsql SECURITY INVOKER SET search_path = public;
REVOKE EXECUTE ON FUNCTION reminder_condition_active_ui_base(uuid, uuid, text, timestamptz) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION reminder_condition_active_ui_base(uuid, uuid, text, timestamptz) TO app_user;
REVOKE EXECUTE ON FUNCTION reminder_condition_active(uuid, uuid, text, timestamptz) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION reminder_condition_active(uuid, uuid, text, timestamptz) TO app_user;

COMMIT;
