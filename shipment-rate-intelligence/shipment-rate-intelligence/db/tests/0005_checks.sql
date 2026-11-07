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

SET app.org_id = 'cccccccc-0000-0000-0000-000000000003';
SELECT seed_default_document_types('cccccccc-0000-0000-0000-000000000003');
SELECT seed_default_reminder_rules('cccccccc-0000-0000-0000-000000000003');
INSERT INTO jobs (id, org_id, client_id, mode, origin, destination, direction)
VALUES ('cccccccc-3333-0000-0000-000000000020', 'cccccccc-0000-0000-0000-000000000003',
        'cccccccc-2222-0000-0000-000000000003', 'sea', 'Karachi', 'Jebel Ali', 'import');
SELECT id INTO TEMP TABLE test_document_type FROM document_types
 WHERE org_id = 'cccccccc-0000-0000-0000-000000000003' AND code = 'bl_final';
INSERT INTO documents (org_id, job_id, document_type_id, title)
SELECT 'cccccccc-0000-0000-0000-000000000003', 'cccccccc-3333-0000-0000-000000000020', id, 'BL final'
  FROM test_document_type;
SELECT id INTO TEMP TABLE test_document FROM documents
 WHERE job_id = 'cccccccc-3333-0000-0000-000000000020';
INSERT INTO document_versions (org_id, document_id, filename, mime, size_bytes, sha256, storage_key, uploaded_by)
SELECT 'cccccccc-0000-0000-0000-000000000003', id, 'bl-1.pdf', 'application/pdf', 10,
       repeat('a', 64), 'docs/bl-1', 'cccccccc-1111-0000-0000-000000000003' FROM test_document;
INSERT INTO document_versions (org_id, document_id, filename, mime, size_bytes, sha256, storage_key, uploaded_by)
SELECT 'cccccccc-0000-0000-0000-000000000003', id, 'bl-2.pdf', 'application/pdf', 20,
       repeat('b', 64), 'docs/bl-2', 'cccccccc-1111-0000-0000-000000000003' FROM test_document;
INSERT INTO document_versions (org_id, document_id, filename, mime, size_bytes, sha256, storage_key, uploaded_by)
SELECT 'cccccccc-0000-0000-0000-000000000003', id, 'bl-3.pdf', 'application/pdf', 30,
       repeat('c', 64), 'docs/bl-3', 'cccccccc-1111-0000-0000-000000000003' FROM test_document;
DO $$ BEGIN
  IF (SELECT array_agg(version_no ORDER BY version_no) FROM document_versions
      WHERE document_id = (SELECT id FROM test_document)) IS DISTINCT FROM ARRAY[1,2,3] THEN
    RAISE EXCEPTION 'FAILED: document versions did not auto-number 1,2,3';
  END IF;
  RAISE NOTICE 'ok: document versions auto-number 1,2,3';
END $$;
UPDATE document_versions SET status = 'approved' WHERE document_id = (SELECT id FROM test_document) AND version_no = 2;
SELECT pg_temp.expect_fail('file metadata revision update blocked', $$
  UPDATE document_versions SET filename = 'changed.pdf'
   WHERE document_id = (SELECT id FROM test_document) AND version_no = 2$$);
UPDATE document_versions SET status = 'final' WHERE document_id = (SELECT id FROM test_document) AND version_no = 3;
DO $$ BEGIN
  IF (SELECT count(*) FROM document_versions WHERE document_id = (SELECT id FROM test_document) AND status = 'final') <> 1
     OR (SELECT status FROM document_versions WHERE document_id = (SELECT id FROM test_document) AND version_no = 2) IS DISTINCT FROM 'superseded' THEN
    RAISE EXCEPTION 'FAILED: final version did not supersede the previous version';
  END IF;
  RAISE NOTICE 'ok: one final version supersedes earlier versions';
END $$;
SELECT pg_temp.expect_fail('document version delete blocked', $$
  DELETE FROM document_versions WHERE document_id = (SELECT id FROM test_document) AND version_no = 1$$);
INSERT INTO document_forwards (org_id, version_id, to_contact, channel)
SELECT 'cccccccc-0000-0000-0000-000000000003', id, 'ops@example.com', 'email'
  FROM document_versions WHERE document_id = (SELECT id FROM test_document) AND status = 'final';
SELECT pg_temp.expect_fail('forward record update blocked', $$
  UPDATE document_forwards SET notes = 'changed' WHERE to_contact = 'ops@example.com'$$);
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM job_missing_documents WHERE job_id = 'cccccccc-3333-0000-0000-000000000020' AND code = 'commercial_invoice') THEN
    RAISE EXCEPTION 'FAILED: import required document is missing from view';
  END IF;
  IF EXISTS (SELECT 1 FROM job_missing_documents WHERE job_id = 'cccccccc-3333-0000-0000-000000000020' AND code = 'bl_final') THEN
    RAISE EXCEPTION 'FAILED: forwarded final document remains missing';
  END IF;
  RAISE NOTICE 'ok: import missing-documents view distinguishes required and complete documents';
END $$;
SELECT evaluate_reminders('cccccccc-0000-0000-0000-000000000003', now());
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM reminders WHERE job_id = 'cccccccc-3333-0000-0000-000000000020' AND rule_code = 'document_missing') THEN
    RAISE EXCEPTION 'FAILED: document_missing reminder did not fire';
  END IF;
  IF (SELECT evaluate_reminders('cccccccc-0000-0000-0000-000000000003', now())) <> 0 THEN
    RAISE EXCEPTION 'FAILED: document reminders were not idempotent';
  END IF;
  RAISE NOTICE 'ok: document reminder fires and deduplicates';
END $$;
RESET app.org_id;
DROP TABLE test_document_type;
DROP TABLE test_document;
