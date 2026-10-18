-- 0007_audit_chat.sql
-- Full business-table audit coverage and confirm-before-save chatbot proposals.

BEGIN;

ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS changed_fields text[];
ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS reason text;
ALTER TABLE chat_messages ADD CONSTRAINT chat_messages_org_id_id_uq UNIQUE (org_id, id);

CREATE OR REPLACE FUNCTION audit_business_change() RETURNS trigger AS $$
#variable_conflict use_column
DECLARE
  v_old_json jsonb;
  v_new_json jsonb;
  v_entity uuid;
  v_changed text[];
  v_field text;
BEGIN
  v_old_json := CASE WHEN TG_OP IN ('UPDATE', 'DELETE') THEN to_jsonb(OLD) END;
  v_new_json := CASE WHEN TG_OP IN ('INSERT', 'UPDATE') THEN to_jsonb(NEW) END;
  v_entity := coalesce(
    nullif(coalesce(v_new_json, v_old_json)->>'id', '')::uuid,
    nullif(coalesce(v_new_json, v_old_json)->>'job_id', '')::uuid,
    nullif(coalesce(v_new_json, v_old_json)->>'invoice_id', '')::uuid
  );
  IF TG_OP = 'UPDATE' THEN
    FOR v_field IN
      SELECT old_fields.field_name
      FROM jsonb_each(v_old_json) AS old_fields(field_name, field_value)
    LOOP
      IF (v_old_json->v_field) IS DISTINCT FROM (v_new_json->v_field) THEN
        v_changed := array_append(v_changed, v_field);
      END IF;
    END LOOP;
    FOR v_field IN
      SELECT new_fields.field_name
      FROM jsonb_object_keys(v_new_json) AS new_fields(field_name)
    LOOP
      IF NOT (v_old_json ? v_field) THEN
        v_changed := array_append(v_changed, v_field);
      END IF;
    END LOOP;
  END IF;
  INSERT INTO audit_log (
    org_id, actor_user_id, action, entity_type, entity_id,
    before_data, after_data, request_id, changed_fields, reason
  ) VALUES (
    coalesce(NEW.org_id, OLD.org_id),
    nullif(current_setting('app.user_id', true), '')::uuid,
    lower(TG_OP), TG_TABLE_NAME, v_entity,
    v_old_json, v_new_json, nullif(current_setting('app.request_id', true), ''),
    v_changed, nullif(current_setting('app.change_reason', true), '')
  );
  RETURN coalesce(NEW, OLD);
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public;
REVOKE EXECUTE ON FUNCTION audit_business_change() FROM PUBLIC;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY[
    'jobs','job_references','containers','voyages','job_charges','shipment_events',
    'documents','document_versions','document_forwards','invoices','invoice_lines',
    'supplier_bills','payments_received','payments_made','parties','org_settings'
  ] LOOP
    EXECUTE format('DROP TRIGGER IF EXISTS audit_business_change ON %I', t);
    EXECUTE format('CREATE TRIGGER audit_business_change AFTER INSERT OR UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION audit_business_change()', t);
  END LOOP;
END $$;

CREATE VIEW job_history WITH (security_invoker = true) AS
SELECT e.org_id, e.job_id, e.occurred_at AS occurred_at, 'event'::text AS source,
       e.event_type AS action, e.id::text AS record_id, e.notes AS detail
  FROM shipment_events e
UNION ALL
SELECT a.org_id,
       coalesce(a.entity_id, (a.after_data->>'job_id')::uuid, (a.before_data->>'job_id')::uuid),
       a.created_at, 'audit', a.action, a.id::text, a.reason
  FROM audit_log a
 WHERE a.entity_type IN (
   'jobs','job_references','containers','voyages','job_charges','shipment_events',
   'documents','document_versions','document_forwards','invoices','invoice_lines',
   'supplier_bills','payments_received','payments_made'
 );

CREATE TABLE chat_proposals (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id        uuid NOT NULL,
  session_id    uuid,
  message_id    uuid,
  action_type   text NOT NULL CHECK (action_type IN (
    'add_event','set_eta','add_container','set_container_number',
    'add_reference','add_charge','record_payment','add_note')),
  job_id        uuid NOT NULL,
  payload       jsonb NOT NULL,
  summary       text NOT NULL,
  status        text NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending','confirmed','rejected','expired','failed')),
  proposed_at   timestamptz NOT NULL DEFAULT now(),
  decided_by    uuid,
  decided_at    timestamptz,
  result        jsonb,
  error         text,
  UNIQUE (org_id, id),
  FOREIGN KEY (org_id, session_id) REFERENCES chat_sessions (org_id, id),
  FOREIGN KEY (org_id, message_id) REFERENCES chat_messages (org_id, id),
  FOREIGN KEY (org_id, job_id) REFERENCES jobs (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, decided_by) REFERENCES users (org_id, id)
);
CREATE INDEX chat_proposals_job_idx ON chat_proposals (org_id, job_id, status);

CREATE OR REPLACE FUNCTION apply_chat_proposal(
  p_org uuid, p_proposal_id uuid, p_user uuid
) RETURNS jsonb AS $$
DECLARE
  p chat_proposals%ROWTYPE;
  event_id uuid;
  reference_id uuid;
  container_id uuid;
  charge_id uuid;
BEGIN
  IF nullif(current_setting('app.org_id', true), '')::uuid IS DISTINCT FROM p_org THEN
    RAISE EXCEPTION 'proposal organization does not match app.org_id';
  END IF;
  SELECT * INTO p FROM chat_proposals WHERE org_id = p_org AND id = p_proposal_id FOR UPDATE;
  IF p.id IS NULL THEN RAISE EXCEPTION 'proposal not found'; END IF;
  IF p.status <> 'pending' THEN RETURN coalesce(p.result, jsonb_build_object('status', p.status)); END IF;
  IF p.action_type = 'add_event' THEN
    IF NOT (p.payload ? 'event_type' AND p.payload ? 'occurred_at') THEN
      RAISE EXCEPTION 'add_event payload requires event_type and occurred_at';
    END IF;
    INSERT INTO shipment_events (org_id, job_id, event_type, occurred_at, source, notes, recorded_by)
    VALUES (p_org, p.job_id, p.payload->>'event_type', (p.payload->>'occurred_at')::timestamptz,
            'chatbot', p.payload->>'notes', p_user) RETURNING id INTO event_id;
    UPDATE chat_proposals SET status='confirmed', decided_by=p_user, decided_at=now(),
      result=jsonb_build_object('event_id', event_id) WHERE id=p.id;
  ELSIF p.action_type = 'set_eta' THEN
    UPDATE voyages SET eta=(p.payload->>'eta')::timestamptz
     WHERE org_id=p_org AND job_id=p.job_id AND id=(p.payload->>'voyage_id')::uuid
     RETURNING id INTO event_id;
    IF event_id IS NULL THEN RAISE EXCEPTION 'voyage not found'; END IF;
    UPDATE chat_proposals SET status='confirmed', decided_by=p_user, decided_at=now(),
      result=jsonb_build_object('voyage_id', event_id) WHERE id=p.id;
  ELSIF p.action_type = 'add_container' THEN
    INSERT INTO containers (org_id, job_id, size_type, container_number, notes)
    VALUES (p_org, p.job_id, p.payload->>'size_type', p.payload->>'container_number', p.payload->>'notes')
    RETURNING id INTO container_id;
    UPDATE chat_proposals SET status='confirmed', decided_by=p_user, decided_at=now(),
      result=jsonb_build_object('container_id', container_id) WHERE id=p.id;
  ELSIF p.action_type = 'set_container_number' THEN
    UPDATE containers SET container_number=p.payload->>'container_number'
     WHERE org_id=p_org AND job_id=p.job_id AND id=(p.payload->>'container_id')::uuid
     RETURNING id INTO container_id;
    IF container_id IS NULL THEN RAISE EXCEPTION 'container not found'; END IF;
    UPDATE chat_proposals SET status='confirmed', decided_by=p_user, decided_at=now(),
      result=jsonb_build_object('container_id', container_id) WHERE id=p.id;
  ELSIF p.action_type = 'add_reference' THEN
    INSERT INTO job_references (org_id, job_id, reference_type, reference_value)
    VALUES (p_org, p.job_id, p.payload->>'reference_type', p.payload->>'reference_value')
    RETURNING id INTO reference_id;
    UPDATE chat_proposals SET status='confirmed', decided_by=p_user, decided_at=now(),
      result=jsonb_build_object('reference_id', reference_id) WHERE id=p.id;
  ELSE
    RAISE EXCEPTION 'unsupported proposal action type: %', p.action_type;
  END IF;
  SELECT * INTO p FROM chat_proposals WHERE id=p.id;
  RETURN coalesce(p.result, '{}'::jsonb);
END $$ LANGUAGE plpgsql SECURITY INVOKER SET search_path = public;

CREATE OR REPLACE FUNCTION reject_chat_proposal(p_org uuid, p_proposal_id uuid, p_user uuid, p_reason text DEFAULT NULL)
RETURNS void AS $$
BEGIN
  UPDATE chat_proposals SET status='rejected', decided_by=p_user, decided_at=now(), error=p_reason
   WHERE org_id=p_org AND id=p_proposal_id AND status='pending';
END $$ LANGUAGE plpgsql SECURITY INVOKER SET search_path = public;

CREATE OR REPLACE FUNCTION expire_chat_proposals(p_org uuid, p_before timestamptz)
RETURNS integer AS $$
DECLARE n integer;
BEGIN
  UPDATE chat_proposals SET status='expired', decided_at=now()
   WHERE org_id=p_org AND status='pending' AND proposed_at < p_before;
  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n;
END $$ LANGUAGE plpgsql SECURITY INVOKER SET search_path = public;

ALTER TABLE chat_proposals ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat_proposals FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON chat_proposals
  USING (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
  WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
GRANT SELECT, INSERT ON chat_proposals TO app_user;
GRANT EXECUTE ON FUNCTION apply_chat_proposal(uuid, uuid, uuid),
  reject_chat_proposal(uuid, uuid, uuid, text), expire_chat_proposals(uuid, timestamptz) TO app_user;
REVOKE EXECUTE ON FUNCTION audit_business_change() FROM PUBLIC;

COMMIT;
