-- 0004_events_workflow.sql
-- Append-only shipment events, deterministic reminders, and dashboard attention view.

BEGIN;

CREATE TABLE event_types (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id      uuid NOT NULL,
  code        text NOT NULL CHECK (code ~ '^[a-z0-9_]{2,40}$'),
  name        text NOT NULL,
  is_active   boolean NOT NULL DEFAULT true,
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id),
  UNIQUE (org_id, code),
  FOREIGN KEY (org_id) REFERENCES organizations(id)
);
CREATE INDEX event_types_active_idx ON event_types (org_id, is_active, code);
CREATE TRIGGER event_types_updated BEFORE UPDATE ON event_types
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE OR REPLACE FUNCTION seed_default_event_types(p_org uuid) RETURNS void AS $$
  INSERT INTO event_types (org_id, code, name) VALUES
    (p_org, 'cro_received', 'CRO received'),
    (p_org, 'booking_confirmed', 'Booking confirmed'),
    (p_org, 'container_released', 'Container released'),
    (p_org, 'gate_in', 'Gate in'),
    (p_org, 'loaded', 'Loaded'),
    (p_org, 'sailed', 'Sailed'),
    (p_org, 'arrived', 'Arrived'),
    (p_org, 'discharged', 'Discharged'),
    (p_org, 'customs_cleared', 'Customs cleared'),
    (p_org, 'delivered', 'Delivered'),
    (p_org, 'documents_sent', 'Documents sent'),
    (p_org, 'closed', 'Closed'),
    (p_org, 'other', 'Other')
  ON CONFLICT (org_id, code) DO NOTHING;
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public;
REVOKE EXECUTE ON FUNCTION seed_default_event_types(uuid) FROM PUBLIC;
SELECT seed_default_event_types(id) FROM organizations;

CREATE TABLE shipment_events (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id            uuid NOT NULL,
  job_id            uuid NOT NULL,
  container_id      uuid,
  voyage_id         uuid,
  event_type        text NOT NULL,
  occurred_at       timestamptz NOT NULL,
  recorded_at       timestamptz NOT NULL DEFAULT now(),
  recorded_by       uuid,
  source            text NOT NULL CHECK (source IN ('manual', 'chatbot', 'system')),
  notes             text,
  corrects_event_id uuid,
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id),
  FOREIGN KEY (org_id, job_id) REFERENCES jobs (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, container_id) REFERENCES containers (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, voyage_id) REFERENCES voyages (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, recorded_by) REFERENCES users (org_id, id),
  FOREIGN KEY (org_id, corrects_event_id) REFERENCES shipment_events (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, event_type) REFERENCES event_types (org_id, code)
);
CREATE INDEX shipment_events_job_time_idx ON shipment_events (org_id, job_id, occurred_at DESC, recorded_at DESC);
CREATE INDEX shipment_events_type_idx ON shipment_events (org_id, event_type, occurred_at DESC);
CREATE TRIGGER shipment_events_updated BEFORE UPDATE OR DELETE ON shipment_events
  FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

CREATE VIEW current_events WITH (security_invoker = true) AS
SELECT e.*
  FROM shipment_events e
 WHERE NOT EXISTS (
   SELECT 1 FROM shipment_events correction
    WHERE correction.org_id = e.org_id
      AND correction.corrects_event_id = e.id
 );

-- Preserve every old milestone as an event. The original code is retained in notes.
INSERT INTO shipment_events (
  org_id, job_id, occurred_at, recorded_at, recorded_by, source, event_type, notes
)
SELECT m.org_id,
       m.job_id,
       m.occurred_at,
       m.created_at,
       m.recorded_by,
       CASE WHEN m.source = 'api' THEN 'system' ELSE m.source END,
       'other',
       concat_ws(E'\n', 'Migrated from job_milestones code: ' || mt.code, m.notes)
  FROM job_milestones m
  JOIN milestone_types mt ON mt.org_id = m.org_id AND mt.id = m.milestone_type_id;

CREATE OR REPLACE FUNCTION suggest_operational_status(p_job_id uuid) RETURNS text AS $$
DECLARE
  suggested text;
BEGIN
  SELECT CASE event_type
           WHEN 'closed' THEN 'closed'
           WHEN 'delivered' THEN 'delivered'
           WHEN 'arrived' THEN 'arrived'
           WHEN 'sailed' THEN 'in_transit'
           WHEN 'booking_confirmed' THEN 'booked'
           ELSE NULL
         END
    INTO suggested
    FROM current_events
   WHERE job_id = p_job_id
   ORDER BY occurred_at DESC, recorded_at DESC
   LIMIT 1;
  RETURN suggested;
END $$ LANGUAGE plpgsql SECURITY INVOKER SET search_path = public;
REVOKE EXECUTE ON FUNCTION suggest_operational_status(uuid) FROM PUBLIC;

CREATE TABLE reminder_rules (
  org_id      uuid NOT NULL,
  code        text NOT NULL,
  enabled     boolean NOT NULL DEFAULT true,
  params      jsonb NOT NULL DEFAULT '{}',
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (org_id, code),
  FOREIGN KEY (org_id) REFERENCES organizations(id)
);
CREATE TRIGGER reminder_rules_updated BEFORE UPDATE ON reminder_rules
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE OR REPLACE FUNCTION seed_default_reminder_rules(p_org uuid) RETURNS void AS $$
  INSERT INTO reminder_rules (org_id, code, params) VALUES
    (p_org, 'container_number_missing', '{"days": 3}'::jsonb),
    (p_org, 'eta_missing', '{}'::jsonb),
    (p_org, 'bl_missing', '{}'::jsonb),
    (p_org, 'delivered_not_invoiced', '{"days": 3}'::jsonb),
    (p_org, 'charge_rate_missing', '{}'::jsonb),
    (p_org, 'no_update', '{"days": 3}'::jsonb),
    (p_org, 'eta_passed_no_arrival', '{}'::jsonb)
  ON CONFLICT (org_id, code) DO NOTHING;
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public;
REVOKE EXECUTE ON FUNCTION seed_default_reminder_rules(uuid) FROM PUBLIC;
SELECT seed_default_reminder_rules(id) FROM organizations;

CREATE TABLE reminders (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id         uuid NOT NULL,
  job_id         uuid NOT NULL,
  rule_code      text NOT NULL,
  message        text NOT NULL,
  severity       text NOT NULL CHECK (severity IN ('info', 'warn', 'urgent')),
  due_at         timestamptz NOT NULL,
  status         text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'snoozed', 'done', 'dismissed')),
  snoozed_until  timestamptz,
  resolved_at    timestamptz,
  dedupe_key     text NOT NULL,
  created_at     timestamptz NOT NULL DEFAULT now(),
  updated_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id),
  UNIQUE (org_id, dedupe_key),
  FOREIGN KEY (org_id, job_id) REFERENCES jobs (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, rule_code) REFERENCES reminder_rules (org_id, code)
);
CREATE INDEX reminders_open_idx ON reminders (org_id, status, severity, due_at);
CREATE INDEX reminders_job_idx ON reminders (org_id, job_id, status);
CREATE TRIGGER reminders_updated BEFORE UPDATE ON reminders
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE OR REPLACE FUNCTION reminder_condition_active(
  p_org uuid,
  p_job_id uuid,
  p_rule_code text,
  p_now timestamptz
) RETURNS boolean AS $$
DECLARE
  active boolean := false;
  threshold int;
BEGIN
  SELECT coalesce((params->>'days')::int, 3) INTO threshold
    FROM reminder_rules WHERE org_id = p_org AND code = p_rule_code;

  CASE p_rule_code
    WHEN 'container_number_missing' THEN
      SELECT j.operational_status = 'booked'
         AND j.created_at + make_interval(days => threshold) <= p_now
         AND NOT EXISTS (SELECT 1 FROM containers c WHERE c.org_id = p_org AND c.job_id = p_job_id AND c.container_number IS NOT NULL)
        INTO active FROM jobs j WHERE j.org_id = p_org AND j.id = p_job_id;
    WHEN 'eta_missing' THEN
      SELECT j.operational_status = 'booked'
         AND NOT EXISTS (SELECT 1 FROM voyages v WHERE v.org_id = p_org AND v.job_id = p_job_id AND v.eta IS NOT NULL)
        INTO active FROM jobs j WHERE j.org_id = p_org AND j.id = p_job_id;
    WHEN 'bl_missing' THEN
      SELECT EXISTS (SELECT 1 FROM jobs j WHERE j.org_id = p_org AND j.id = p_job_id AND j.operational_status = 'in_transit')
         AND NOT EXISTS (SELECT 1 FROM job_references r WHERE r.org_id = p_org AND r.job_id = p_job_id AND r.reference_type = 'bl_number')
        INTO active;
    WHEN 'delivered_not_invoiced' THEN
      SELECT j.operational_status = 'delivered'
         AND j.financial_status = 'not_invoiced'
         AND j.updated_at + make_interval(days => threshold) <= p_now
        INTO active FROM jobs j WHERE j.org_id = p_org AND j.id = p_job_id;
    WHEN 'charge_rate_missing' THEN
      SELECT EXISTS (SELECT 1 FROM job_charges c WHERE c.org_id = p_org AND c.job_id = p_job_id AND c.status <> 'void' AND c.exchange_rate_to_base IS NULL)
        INTO active;
    WHEN 'no_update' THEN
      SELECT j.operational_status = 'new'
         AND j.updated_at + make_interval(days => threshold) <= p_now
         AND NOT EXISTS (SELECT 1 FROM shipment_events e WHERE e.org_id = p_org AND e.job_id = p_job_id AND e.occurred_at >= j.updated_at)
        INTO active FROM jobs j WHERE j.org_id = p_org AND j.id = p_job_id;
    WHEN 'eta_passed_no_arrival' THEN
      SELECT EXISTS (SELECT 1 FROM voyages v WHERE v.org_id = p_org AND v.job_id = p_job_id AND v.eta < p_now)
         AND NOT EXISTS (SELECT 1 FROM current_events e WHERE e.org_id = p_org AND e.job_id = p_job_id AND e.event_type = 'arrived')
        INTO active;
    ELSE
      active := false;
  END CASE;
  RETURN coalesce(active, false);
END $$ LANGUAGE plpgsql SECURITY INVOKER SET search_path = public;
REVOKE EXECUTE ON FUNCTION reminder_condition_active(uuid, uuid, text, timestamptz) FROM PUBLIC;

CREATE OR REPLACE FUNCTION evaluate_reminders(p_org uuid, p_now timestamptz) RETURNS integer AS $$
DECLARE
  rule_row record;
  job_row record;
  created_count integer := 0;
  reminder_due timestamptz;
  reminder_severity text;
  reminder_message text;
  reminder_key text;
BEGIN
  IF nullif(current_setting('app.org_id', true), '')::uuid IS DISTINCT FROM p_org THEN
    RAISE EXCEPTION 'reminder evaluation requires the current organization';
  END IF;

  FOR rule_row IN SELECT * FROM reminder_rules WHERE org_id = p_org AND enabled LOOP
    FOR job_row IN SELECT id, job_number FROM jobs WHERE org_id = p_org AND deleted_at IS NULL LOOP
      IF reminder_condition_active(p_org, job_row.id, rule_row.code, p_now) THEN
        reminder_due := p_now;
        reminder_severity := CASE rule_row.code
          WHEN 'eta_passed_no_arrival' THEN 'urgent'
          WHEN 'delivered_not_invoiced' THEN 'warn'
          WHEN 'charge_rate_missing' THEN 'warn'
          ELSE 'info'
        END;
        reminder_message := replace(rule_row.code, '_', ' ') || ' for ' || job_row.job_number;
        reminder_key := rule_row.code || ':' || job_row.id::text;
        INSERT INTO reminders (org_id, job_id, rule_code, message, severity, due_at, dedupe_key)
        VALUES (p_org, job_row.id, rule_row.code, reminder_message, reminder_severity, reminder_due, reminder_key)
        ON CONFLICT (org_id, dedupe_key) DO NOTHING;
        IF FOUND THEN created_count := created_count + 1; END IF;
      END IF;
    END LOOP;
  END LOOP;

  FOR rule_row IN SELECT * FROM reminders WHERE org_id = p_org AND status = 'open' LOOP
    IF NOT reminder_condition_active(p_org, rule_row.job_id, rule_row.rule_code, p_now) THEN
      UPDATE reminders SET status = 'done', resolved_at = p_now WHERE id = rule_row.id;
    END IF;
  END LOOP;
  RETURN created_count;
END $$ LANGUAGE plpgsql SECURITY INVOKER SET search_path = public;
REVOKE EXECUTE ON FUNCTION evaluate_reminders(uuid, timestamptz) FROM PUBLIC;

CREATE VIEW job_attention WITH (security_invoker = true) AS
SELECT j.org_id,
       j.id AS job_id,
       j.job_number,
       count(r.id) FILTER (WHERE r.status = 'open') AS open_reminder_count,
       max(r.severity) FILTER (WHERE r.status = 'open') AS highest_severity,
       latest.latest_event_at,
       coalesce(jp.profit_incomplete, false) AS profit_incomplete
  FROM jobs j
  LEFT JOIN reminders r ON r.org_id = j.org_id AND r.job_id = j.id
  LEFT JOIN job_profit jp ON jp.org_id = j.org_id AND jp.job_id = j.id
  LEFT JOIN LATERAL (
    SELECT max(e.occurred_at) AS latest_event_at
      FROM current_events e
     WHERE e.org_id = j.org_id AND e.job_id = j.id
  ) latest ON true
 WHERE j.deleted_at IS NULL
 GROUP BY j.org_id, j.id, j.job_number, latest.latest_event_at, jp.profit_incomplete;

ALTER TABLE event_types ENABLE ROW LEVEL SECURITY;
ALTER TABLE event_types FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON event_types USING (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
  WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
ALTER TABLE shipment_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE shipment_events FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON shipment_events USING (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
  WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
ALTER TABLE reminder_rules ENABLE ROW LEVEL SECURITY;
ALTER TABLE reminder_rules FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON reminder_rules USING (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
  WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
ALTER TABLE reminders ENABLE ROW LEVEL SECURITY;
ALTER TABLE reminders FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON reminders USING (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
  WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);

GRANT SELECT, INSERT ON event_types, shipment_events TO app_user;
GRANT SELECT ON current_events, job_attention TO app_user;
GRANT SELECT ON reminder_rules TO app_user;
GRANT SELECT, UPDATE ON reminders TO app_user;
GRANT EXECUTE ON FUNCTION suggest_operational_status(uuid), evaluate_reminders(uuid, timestamptz) TO app_user;

COMMIT;
