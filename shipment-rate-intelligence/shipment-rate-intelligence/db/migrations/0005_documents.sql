-- 0005_documents.sql
-- Document types, immutable file metadata revisions, forwarding, and reminders.

BEGIN;

CREATE TABLE document_types (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id          uuid NOT NULL,
  code            text NOT NULL CHECK (code ~ '^[a-z0-9_]{2,40}$'),
  name            text NOT NULL CHECK (length(btrim(name)) > 0),
  required_import boolean NOT NULL DEFAULT false,
  required_export boolean NOT NULL DEFAULT false,
  is_active       boolean NOT NULL DEFAULT true,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id),
  UNIQUE (org_id, code),
  FOREIGN KEY (org_id) REFERENCES organizations(id)
);
CREATE INDEX document_types_active_idx ON document_types (org_id, is_active, code);
CREATE TRIGGER document_types_updated BEFORE UPDATE ON document_types
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE OR REPLACE FUNCTION seed_default_document_types(p_org uuid) RETURNS void AS $$
  INSERT INTO document_types (org_id, code, name, required_import, required_export) VALUES
    (p_org, 'cro', 'CRO', false, true),
    (p_org, 'booking_confirmation', 'Booking confirmation', true, true),
    (p_org, 'bl_draft', 'BL draft', true, true),
    (p_org, 'bl_final', 'BL final', true, true),
    (p_org, 'commercial_invoice', 'Commercial invoice', true, true),
    (p_org, 'packing_list', 'Packing list', true, true),
    (p_org, 'customs', 'Customs', true, false),
    (p_org, 'delivery_order', 'Delivery order', true, false),
    (p_org, 'other', 'Other', false, false)
  ON CONFLICT (org_id, code) DO NOTHING;
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public;
REVOKE EXECUTE ON FUNCTION seed_default_document_types(uuid) FROM PUBLIC;
SELECT seed_default_document_types(id) FROM organizations;

CREATE OR REPLACE FUNCTION seed_default_reminder_rules(p_org uuid) RETURNS void AS $$
  INSERT INTO reminder_rules (org_id, code, params) VALUES
    (p_org, 'container_number_missing', '{"days": 3}'::jsonb),
    (p_org, 'eta_missing', '{}'::jsonb),
    (p_org, 'bl_missing', '{}'::jsonb),
    (p_org, 'delivered_not_invoiced', '{"days": 3}'::jsonb),
    (p_org, 'charge_rate_missing', '{}'::jsonb),
    (p_org, 'no_update', '{"days": 3}'::jsonb),
    (p_org, 'eta_passed_no_arrival', '{}'::jsonb),
    (p_org, 'document_missing', '{}'::jsonb),
    (p_org, 'draft_not_approved', '{"days": 3}'::jsonb),
    (p_org, 'final_not_forwarded', '{}'::jsonb)
  ON CONFLICT (org_id, code) DO NOTHING;
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public;
REVOKE EXECUTE ON FUNCTION seed_default_reminder_rules(uuid) FROM PUBLIC;
SELECT seed_default_reminder_rules(id) FROM organizations;

CREATE TABLE documents (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id        uuid NOT NULL,
  job_id        uuid NOT NULL,
  document_type_id uuid NOT NULL,
  title         text NOT NULL CHECK (length(btrim(title)) > 0),
  container_id  uuid,
  voyage_id     uuid,
  created_by    uuid,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id),
  UNIQUE (org_id, job_id, document_type_id),
  FOREIGN KEY (org_id, job_id) REFERENCES jobs (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, document_type_id) REFERENCES document_types (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, container_id) REFERENCES containers (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, voyage_id) REFERENCES voyages (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, created_by) REFERENCES users (org_id, id)
);
CREATE INDEX documents_job_idx ON documents (org_id, job_id);
CREATE TRIGGER documents_updated BEFORE UPDATE ON documents
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE document_versions (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id        uuid NOT NULL,
  document_id   uuid NOT NULL,
  version_no    int NOT NULL CHECK (version_no > 0),
  filename      text NOT NULL CHECK (length(btrim(filename)) > 0),
  mime          text NOT NULL CHECK (length(btrim(mime)) > 0),
  size_bytes    bigint NOT NULL CHECK (size_bytes >= 0),
  sha256        text NOT NULL CHECK (sha256 ~ '^[0-9a-fA-F]{64}$'),
  storage_key   text NOT NULL CHECK (length(btrim(storage_key)) > 0),
  status        text NOT NULL DEFAULT 'draft'
                CHECK (status IN ('draft','sent_for_review','approved','final','superseded')),
  uploaded_by   uuid,
  notes         text,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id),
  UNIQUE (org_id, document_id, version_no),
  FOREIGN KEY (org_id, document_id) REFERENCES documents (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, uploaded_by) REFERENCES users (org_id, id)
);
CREATE INDEX document_versions_document_idx ON document_versions (org_id, document_id, version_no DESC);
CREATE UNIQUE INDEX document_versions_one_final_uq
  ON document_versions (org_id, document_id) WHERE status = 'final';

CREATE OR REPLACE FUNCTION document_versions_prepare() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    PERFORM pg_advisory_xact_lock(hashtextextended(NEW.org_id::text || ':' || NEW.document_id::text, 0));
    SELECT coalesce(max(version_no), 0) + 1 INTO NEW.version_no
      FROM document_versions
     WHERE org_id = NEW.org_id AND document_id = NEW.document_id;
  ELSE
    IF NEW.filename IS DISTINCT FROM OLD.filename
       OR NEW.mime IS DISTINCT FROM OLD.mime
       OR NEW.size_bytes IS DISTINCT FROM OLD.size_bytes
       OR NEW.sha256 IS DISTINCT FROM OLD.sha256
       OR NEW.storage_key IS DISTINCT FROM OLD.storage_key
       OR NEW.version_no IS DISTINCT FROM OLD.version_no
       OR NEW.document_id IS DISTINCT FROM OLD.document_id
       OR NEW.org_id IS DISTINCT FROM OLD.org_id THEN
      RAISE EXCEPTION 'document file metadata is immutable; upload a new version';
    END IF;
  END IF;
  IF NEW.status = 'final' THEN
    UPDATE document_versions
       SET status = 'superseded'
     WHERE org_id = NEW.org_id AND document_id = NEW.document_id
       AND id IS DISTINCT FROM NEW.id AND status <> 'superseded';
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER document_versions_prepare BEFORE INSERT OR UPDATE ON document_versions
  FOR EACH ROW EXECUTE FUNCTION document_versions_prepare();
CREATE TRIGGER document_versions_updated BEFORE UPDATE ON document_versions
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER document_versions_no_delete BEFORE DELETE ON document_versions
  FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

CREATE TABLE document_forwards (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id        uuid NOT NULL,
  version_id    uuid NOT NULL,
  to_party_id   uuid,
  to_contact    text,
  channel       text NOT NULL CHECK (channel IN ('email','whatsapp','hand','courier','other')),
  forwarded_at  timestamptz NOT NULL DEFAULT now(),
  forwarded_by  uuid,
  notes         text,
  created_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id),
  FOREIGN KEY (org_id, version_id) REFERENCES document_versions (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, to_party_id) REFERENCES parties (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, forwarded_by) REFERENCES users (org_id, id)
);
CREATE INDEX document_forwards_version_idx ON document_forwards (org_id, version_id, forwarded_at DESC);
CREATE TRIGGER document_forwards_no_mutation BEFORE UPDATE OR DELETE ON document_forwards
  FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

CREATE VIEW job_missing_documents WITH (security_invoker = true) AS
SELECT j.org_id, j.id AS job_id, j.job_number, dt.id AS document_type_id,
       dt.code, dt.name
  FROM jobs j
  JOIN document_types dt
    ON dt.org_id = j.org_id AND dt.is_active
   AND ((j.direction = 'import' AND dt.required_import)
     OR (j.direction = 'export' AND dt.required_export))
 WHERE j.deleted_at IS NULL
   AND (
     NOT EXISTS (
       SELECT 1 FROM documents d
       JOIN document_versions v ON v.org_id = d.org_id AND v.document_id = d.id
       WHERE d.org_id = j.org_id AND d.job_id = j.id AND d.document_type_id = dt.id
     )
     OR EXISTS (
       SELECT 1 FROM documents d
       WHERE d.org_id = j.org_id AND d.job_id = j.id AND d.document_type_id = dt.id
         AND NOT EXISTS (
           SELECT 1 FROM document_versions v
           WHERE v.org_id = d.org_id AND v.document_id = d.id
             AND v.status NOT IN ('draft', 'superseded')
         )
     )
     OR EXISTS (
       SELECT 1 FROM documents d
       JOIN document_versions v ON v.org_id = d.org_id AND v.document_id = d.id
       WHERE d.org_id = j.org_id AND d.job_id = j.id AND d.document_type_id = dt.id
         AND v.status = 'final'
         AND NOT EXISTS (
           SELECT 1 FROM document_forwards f
           WHERE f.org_id = v.org_id AND f.version_id = v.id
         )
     )
   );

ALTER FUNCTION reminder_condition_active(uuid, uuid, text, timestamptz)
  RENAME TO reminder_condition_active_base;
ALTER FUNCTION evaluate_reminders(uuid, timestamptz)
  RENAME TO evaluate_reminders_base;

CREATE OR REPLACE FUNCTION reminder_condition_active(
  p_org uuid, p_job_id uuid, p_rule_code text, p_now timestamptz
) RETURNS boolean AS $$
DECLARE
  active boolean;
  threshold int;
BEGIN
  IF p_rule_code IN ('document_missing', 'draft_not_approved', 'final_not_forwarded') THEN
    SELECT CASE p_rule_code
      WHEN 'document_missing' THEN EXISTS (SELECT 1 FROM job_missing_documents WHERE org_id = p_org AND job_id = p_job_id)
      WHEN 'draft_not_approved' THEN EXISTS (
        SELECT 1 FROM documents d JOIN document_versions v ON v.org_id = d.org_id AND v.document_id = d.id
        JOIN reminder_rules rr ON rr.org_id = p_org AND rr.code = p_rule_code
        WHERE d.org_id = p_org AND d.job_id = p_job_id AND v.status = 'draft'
          AND v.created_at + make_interval(days => coalesce((rr.params->>'days')::int, 3)) <= p_now)
      WHEN 'final_not_forwarded' THEN EXISTS (
        SELECT 1 FROM documents d JOIN document_versions v ON v.org_id = d.org_id AND v.document_id = d.id
        WHERE d.org_id = p_org AND d.job_id = p_job_id AND v.status = 'final'
          AND NOT EXISTS (SELECT 1 FROM document_forwards f WHERE f.org_id = v.org_id AND f.version_id = v.id))
    END INTO active;
    RETURN coalesce(active, false);
  END IF;
  RETURN reminder_condition_active_base(p_org, p_job_id, p_rule_code, p_now);
END $$ LANGUAGE plpgsql SECURITY INVOKER SET search_path = public;
REVOKE EXECUTE ON FUNCTION reminder_condition_active(uuid, uuid, text, timestamptz) FROM PUBLIC;

CREATE OR REPLACE FUNCTION evaluate_reminders(p_org uuid, p_now timestamptz) RETURNS integer AS $$
DECLARE
  created_count integer;
  rule_row record;
  job_row record;
  reminder_key text;
BEGIN
  created_count := evaluate_reminders_base(p_org, p_now);
  FOR rule_row IN
    SELECT * FROM reminder_rules
     WHERE org_id = p_org AND enabled
       AND code IN ('document_missing', 'draft_not_approved', 'final_not_forwarded')
  LOOP
    FOR job_row IN
      SELECT id, job_number FROM jobs WHERE org_id = p_org AND deleted_at IS NULL
    LOOP
      IF reminder_condition_active(p_org, job_row.id, rule_row.code, p_now) THEN
        reminder_key := rule_row.code || ':' || job_row.id::text;
        INSERT INTO reminders (org_id, job_id, rule_code, message, severity, due_at, dedupe_key)
        VALUES (p_org, job_row.id, rule_row.code,
                replace(rule_row.code, '_', ' ') || ' for ' || job_row.job_number,
                'warn', p_now, reminder_key)
        ON CONFLICT (org_id, dedupe_key) DO NOTHING;
        IF FOUND THEN created_count := created_count + 1; END IF;
      END IF;
    END LOOP;
  END LOOP;
  FOR rule_row IN
    SELECT * FROM reminders
     WHERE org_id = p_org AND status = 'open'
       AND rule_code IN ('document_missing', 'draft_not_approved', 'final_not_forwarded')
  LOOP
    IF NOT reminder_condition_active(p_org, rule_row.job_id, rule_row.rule_code, p_now) THEN
      UPDATE reminders SET status = 'done', resolved_at = p_now WHERE id = rule_row.id;
    END IF;
  END LOOP;
  RETURN created_count;
END $$ LANGUAGE plpgsql SECURITY INVOKER SET search_path = public;
REVOKE EXECUTE ON FUNCTION evaluate_reminders(uuid, timestamptz) FROM PUBLIC;

ALTER TABLE document_types ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_types FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON document_types USING (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
  WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
ALTER TABLE documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE documents FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON documents USING (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
  WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
ALTER TABLE document_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_versions FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON document_versions USING (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
  WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);
ALTER TABLE document_forwards ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_forwards FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON document_forwards USING (org_id = nullif(current_setting('app.org_id', true), '')::uuid)
  WITH CHECK (org_id = nullif(current_setting('app.org_id', true), '')::uuid);

GRANT SELECT, INSERT, UPDATE ON document_types, documents TO app_user;
GRANT SELECT, INSERT, UPDATE ON document_versions TO app_user;
GRANT SELECT, INSERT ON document_forwards TO app_user;
GRANT SELECT ON job_missing_documents TO app_user;
GRANT EXECUTE ON FUNCTION seed_default_document_types(uuid), evaluate_reminders(uuid, timestamptz) TO app_user;

COMMIT;
