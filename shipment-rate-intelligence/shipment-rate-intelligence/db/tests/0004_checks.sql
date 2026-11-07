-- 0004 checks. Run after 0003 checks and all migrations.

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

SELECT seed_default_event_types('cccccccc-0000-0000-0000-000000000003');
SELECT seed_default_reminder_rules('cccccccc-0000-0000-0000-000000000003');

SET app.org_id = 'cccccccc-0000-0000-0000-000000000003';
UPDATE jobs SET operational_status = 'booked'
 WHERE id = 'cccccccc-3333-0000-0000-000000000004';

INSERT INTO shipment_events (id, org_id, job_id, event_type, occurred_at, source, notes)
VALUES ('cccccccc-5555-0000-0000-000000000003', 'cccccccc-0000-0000-0000-000000000003',
        'cccccccc-3333-0000-0000-000000000003', 'loaded', '2027-01-03', 'manual', 'late event');
INSERT INTO shipment_events (org_id, job_id, event_type, occurred_at, source, notes, corrects_event_id)
VALUES ('cccccccc-0000-0000-0000-000000000003', 'cccccccc-3333-0000-0000-000000000003',
        'loaded', '2026-12-20', 'manual', 'correction', 'cccccccc-5555-0000-0000-000000000003');
DO $$ BEGIN
  IF (SELECT count(*) FROM current_events WHERE id = 'cccccccc-5555-0000-0000-000000000003') <> 0
     OR (SELECT count(*) FROM current_events WHERE job_id = 'cccccccc-3333-0000-0000-000000000003' AND event_type = 'loaded') <> 1 THEN
    RAISE EXCEPTION 'FAILED: corrected event was not hidden or late event was rejected';
  END IF;
  RAISE NOTICE 'ok: late events are accepted and corrections hide the old event';
END $$;
SELECT pg_temp.expect_fail('event update blocked', $$
  UPDATE shipment_events SET notes = 'changed' WHERE id = 'cccccccc-5555-0000-0000-000000000003'$$);
SELECT pg_temp.expect_fail('event delete blocked', $$
  DELETE FROM shipment_events WHERE id = 'cccccccc-5555-0000-0000-000000000003'$$);

INSERT INTO jobs (id, org_id, client_id, mode, origin, destination, operational_status, created_at)
VALUES
  ('cccccccc-3333-0000-0000-000000000009', 'cccccccc-0000-0000-0000-000000000003', 'cccccccc-2222-0000-0000-000000000003', 'sea', 'Karachi', 'Jebel Ali', 'new', '2026-12-20'),
  ('cccccccc-3333-0000-0000-000000000010', 'cccccccc-0000-0000-0000-000000000003', 'cccccccc-2222-0000-0000-000000000003', 'sea', 'Karachi', 'Jebel Ali', 'delivered', '2026-12-20'),
  ('cccccccc-3333-0000-0000-000000000011', 'cccccccc-0000-0000-0000-000000000003', 'cccccccc-2222-0000-0000-000000000003', 'sea', 'Karachi', 'Jebel Ali', 'in_transit', '2026-12-20'),
  ('cccccccc-3333-0000-0000-000000000012', 'cccccccc-0000-0000-0000-000000000003', 'cccccccc-2222-0000-0000-000000000003', 'sea', 'Karachi', 'Jebel Ali', 'booked', '2026-12-20');
ALTER TABLE jobs DISABLE TRIGGER jobs_updated;
UPDATE jobs SET updated_at = '2026-12-20' WHERE id IN (
  'cccccccc-3333-0000-0000-000000000009',
  'cccccccc-3333-0000-0000-000000000010',
  'cccccccc-3333-0000-0000-000000000011',
  'cccccccc-3333-0000-0000-000000000012');
ALTER TABLE jobs ENABLE TRIGGER jobs_updated;

INSERT INTO voyages (org_id, job_id, vessel_name, voyage_number, eta)
VALUES ('cccccccc-0000-0000-0000-000000000003', 'cccccccc-3333-0000-0000-000000000012', 'MV Reminder', 'R001', NULL),
       ('cccccccc-0000-0000-0000-000000000003', 'cccccccc-3333-0000-0000-000000000011', 'MV Sailed', 'S001', NULL),
       ('cccccccc-0000-0000-0000-000000000003', 'cccccccc-3333-0000-0000-000000000003', 'MV Old', 'O001', '2026-12-01');
INSERT INTO shipment_events (org_id, job_id, event_type, occurred_at, source)
VALUES ('cccccccc-0000-0000-0000-000000000003', 'cccccccc-3333-0000-0000-000000000011', 'sailed', '2026-12-21', 'system');

DO $$
DECLARE first_count int; second_count int; open_count int;
BEGIN
  first_count := evaluate_reminders('cccccccc-0000-0000-0000-000000000003', '2027-01-10');
  second_count := evaluate_reminders('cccccccc-0000-0000-0000-000000000003', '2027-01-10');
  SELECT count(*) INTO open_count FROM reminders
   WHERE org_id = 'cccccccc-0000-0000-0000-000000000003' AND status = 'open';
  IF first_count < 7 OR second_count <> 0 OR open_count < 7 THEN
    RAISE EXCEPTION 'FAILED: reminders did not fire idempotently (first %, second %, open %)', first_count, second_count, open_count;
  END IF;
  IF (SELECT count(*) FROM reminders WHERE org_id = 'cccccccc-0000-0000-0000-000000000003' AND rule_code = 'container_number_missing') < 1
     OR (SELECT count(*) FROM reminders WHERE org_id = 'cccccccc-0000-0000-0000-000000000003' AND rule_code = 'eta_missing') < 1
     OR (SELECT count(*) FROM reminders WHERE org_id = 'cccccccc-0000-0000-0000-000000000003' AND rule_code = 'bl_missing') < 1
     OR (SELECT count(*) FROM reminders WHERE org_id = 'cccccccc-0000-0000-0000-000000000003' AND rule_code = 'delivered_not_invoiced') < 1
     OR (SELECT count(*) FROM reminders WHERE org_id = 'cccccccc-0000-0000-0000-000000000003' AND rule_code = 'charge_rate_missing') < 1
     OR (SELECT count(*) FROM reminders WHERE org_id = 'cccccccc-0000-0000-0000-000000000003' AND rule_code = 'no_update') < 1
     OR (SELECT count(*) FROM reminders WHERE org_id = 'cccccccc-0000-0000-0000-000000000003' AND rule_code = 'eta_passed_no_arrival') < 1 THEN
    RAISE EXCEPTION 'FAILED: one or more seeded reminder rules did not fire';
  END IF;
  RAISE NOTICE 'ok: all reminder rules fire and repeated evaluation creates no duplicates';
END $$;

UPDATE reminders SET status = 'snoozed', snoozed_until = '2027-01-11'
 WHERE org_id = 'cccccccc-0000-0000-0000-000000000003'
   AND job_id = 'cccccccc-3333-0000-0000-000000000012'
   AND rule_code = 'eta_missing';
SELECT evaluate_reminders('cccccccc-0000-0000-0000-000000000003', '2027-01-10');
DO $$ BEGIN
  IF (SELECT status FROM reminders WHERE org_id = 'cccccccc-0000-0000-0000-000000000003' AND job_id = 'cccccccc-3333-0000-0000-000000000012' AND rule_code = 'eta_missing') <> 'snoozed' THEN
    RAISE EXCEPTION 'FAILED: snoozed reminder changed status';
  END IF;
  RAISE NOTICE 'ok: snoozed reminder stays snoozed';
END $$;

UPDATE jobs SET financial_status = 'invoiced' WHERE id = 'cccccccc-3333-0000-0000-000000000010';
SELECT evaluate_reminders('cccccccc-0000-0000-0000-000000000003', '2027-01-10');
DO $$ BEGIN
  IF (SELECT status FROM reminders WHERE org_id = 'cccccccc-0000-0000-0000-000000000003' AND job_id = 'cccccccc-3333-0000-0000-000000000010' AND rule_code = 'delivered_not_invoiced') <> 'done' THEN
    RAISE EXCEPTION 'FAILED: fixed reminder was not auto-resolved';
  END IF;
  RAISE NOTICE 'ok: fixed reminder auto-resolves';
END $$;

SELECT pg_temp.expect_fail('wrong organization cannot evaluate reminders', $$
  SELECT evaluate_reminders('dddddddd-0000-0000-0000-000000000004', '2027-01-10')$$);

DO $$ BEGIN
  IF (SELECT open_reminder_count FROM job_attention WHERE job_id = 'cccccccc-3333-0000-0000-000000000012') < 1
     OR (SELECT highest_severity FROM job_attention WHERE job_id = 'cccccccc-3333-0000-0000-000000000012') IS NULL THEN
    RAISE EXCEPTION 'FAILED: job_attention counts are wrong';
  END IF;
  RAISE NOTICE 'ok: job_attention reports open reminders and severity';
END $$;
RESET app.org_id;
