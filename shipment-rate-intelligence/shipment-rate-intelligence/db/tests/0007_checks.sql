CREATE OR REPLACE FUNCTION pg_temp.expect_fail(p_label text, p_sql text) RETURNS void AS $$
BEGIN
  EXECUTE p_sql;
  RAISE EXCEPTION 'FAILED: % (statement succeeded but should have been rejected)', p_label;
EXCEPTION WHEN integrity_constraint_violation OR check_violation OR insufficient_privilege
  OR foreign_key_violation OR unique_violation OR not_null_violation OR raise_exception THEN
  IF SQLERRM LIKE 'FAILED:%' THEN RAISE; END IF;
  RAISE NOTICE 'ok: %', p_label;
END $$ LANGUAGE plpgsql;

SET app.org_id = 'cccccccc-0000-0000-0000-000000000003';
SET app.user_id = 'cccccccc-1111-0000-0000-000000000004';
SET app.change_reason = '0007 test update';
UPDATE jobs SET cargo_description = 'audit test' WHERE id = 'cccccccc-3333-0000-0000-000000000003';
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM audit_log WHERE org_id='cccccccc-0000-0000-0000-000000000003'
    AND entity_type='jobs' AND entity_id='cccccccc-3333-0000-0000-000000000003'
    AND before_data IS NOT NULL AND after_data IS NOT NULL AND reason='0007 test update'
    AND 'cargo_description' = ANY(changed_fields)) THEN
    RAISE EXCEPTION 'FAILED: audit update row missing old/new values or reason';
  END IF;
  RAISE NOTICE 'ok: audit captures old/new values, changed fields, and reason';
END $$;
UPDATE org_settings SET value = '{"staff_full_access":false}'::jsonb
 WHERE org_id='cccccccc-0000-0000-0000-000000000003' AND key='staff_full_access';
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM audit_log WHERE org_id='cccccccc-0000-0000-0000-000000000003'
    AND entity_type='org_settings' AND before_data IS NOT NULL AND after_data IS NOT NULL
    AND 'value' = ANY(changed_fields)) THEN
    RAISE EXCEPTION 'FAILED: org_settings audit row missing';
  END IF;
  RAISE NOTICE 'ok: org_settings audit trigger handles key column';
END $$;
SELECT pg_temp.expect_fail('audit append-only', $$
  DELETE FROM audit_log WHERE entity_type='jobs'$$);
INSERT INTO chat_proposals (org_id, job_id, action_type, payload, summary)
VALUES ('cccccccc-0000-0000-0000-000000000003',
        'cccccccc-3333-0000-0000-000000000003', 'add_event',
        '{"event_type":"arrived","occurred_at":"2027-01-04T00:00:00Z","notes":"confirmed by user"}',
        'Record arrival');
SELECT id INTO TEMP TABLE test_proposal FROM chat_proposals ORDER BY proposed_at DESC LIMIT 1;
SELECT apply_chat_proposal('cccccccc-0000-0000-0000-000000000003',
  (SELECT id FROM test_proposal), 'cccccccc-1111-0000-0000-000000000004');
DO $$ BEGIN
  IF (SELECT count(*) FROM shipment_events WHERE job_id='cccccccc-3333-0000-0000-000000000003' AND event_type='arrived') <> 1
     OR (SELECT status FROM chat_proposals WHERE id=(SELECT id FROM test_proposal)) IS DISTINCT FROM 'confirmed'
     OR NOT EXISTS (SELECT 1 FROM audit_log WHERE entity_type='shipment_events' AND action='insert') THEN
    RAISE EXCEPTION 'FAILED: chat proposal did not create audited event';
  END IF;
  RAISE NOTICE 'ok: confirmed add_event proposal creates event and audit';
END $$;
SELECT apply_chat_proposal('cccccccc-0000-0000-0000-000000000003',
  (SELECT id FROM test_proposal), 'cccccccc-1111-0000-0000-000000000004');
DO $$ BEGIN
  IF (SELECT count(*) FROM shipment_events WHERE job_id='cccccccc-3333-0000-0000-000000000003' AND event_type='arrived') <> 1 THEN
    RAISE EXCEPTION 'FAILED: confirming proposal twice changed data';
  END IF;
  RAISE NOTICE 'ok: confirming a proposal twice is idempotent';
END $$;
SELECT pg_temp.expect_fail('unknown proposal action rejected', $$
  INSERT INTO chat_proposals (org_id, job_id, action_type, payload, summary)
  VALUES ('cccccccc-0000-0000-0000-000000000003',
          'cccccccc-3333-0000-0000-000000000003', 'unknown', '{}', 'bad')$$);
CREATE TEMP TABLE bad_proposal (id uuid);
WITH inserted AS (
  INSERT INTO chat_proposals (org_id, job_id, action_type, payload, summary)
  VALUES ('cccccccc-0000-0000-0000-000000000003',
          'cccccccc-3333-0000-0000-000000000003', 'add_event', '{}', 'bad')
  RETURNING id
)
INSERT INTO bad_proposal SELECT id FROM inserted;
SELECT pg_temp.expect_fail('bad add_event payload rejected', $$
  SELECT apply_chat_proposal(
    'cccccccc-0000-0000-0000-000000000003',
    (SELECT id FROM bad_proposal),
    'cccccccc-1111-0000-0000-000000000004')$$);
RESET app.change_reason;
RESET app.user_id;
RESET app.org_id;
DROP TABLE test_proposal;
DROP TABLE bad_proposal;
