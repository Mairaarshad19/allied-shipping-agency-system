-- 0008 permission checks. Run after all migrations and existing fixtures.

SELECT set_config('test.org_a', (SELECT id::text FROM organizations WHERE slug = 'org-c'), false);
SELECT set_config('test.org_b', (SELECT id::text FROM organizations WHERE slug = 'org-d'), false);

SELECT seed_default_document_types(current_setting('test.org_a')::uuid);
SELECT seed_default_document_types(current_setting('test.org_b')::uuid);
SELECT seed_default_reminder_rules(current_setting('test.org_a')::uuid);
SELECT seed_default_reminder_rules(current_setting('test.org_b')::uuid);

INSERT INTO jobs (org_id, client_id, mode, origin, destination, direction)
SELECT a.id, p.id, 'sea', 'Karachi', 'Jebel Ali', 'import'
FROM organizations a
JOIN parties p ON p.org_id = a.id AND 'client' = ANY(p.party_types)
WHERE a.id = current_setting('test.org_a')::uuid
RETURNING set_config('test.job_a', id::text, false);

INSERT INTO jobs (org_id, client_id, mode, origin, destination, direction)
SELECT b.id, p.id, 'sea', 'Shanghai', 'Karachi', 'import'
FROM organizations b
JOIN parties p ON p.org_id = b.id AND 'client' = ANY(p.party_types)
WHERE b.id = current_setting('test.org_b')::uuid
RETURNING set_config('test.job_b', id::text, false);

INSERT INTO chat_proposals (org_id, job_id, action_type, payload, summary)
VALUES (
  current_setting('test.org_a')::uuid,
  current_setting('test.job_a')::uuid,
  'add_event',
  '{"event_type":"arrived","occurred_at":"2027-01-04T00:00:00Z","notes":"Org A proposal"}',
  'Org A event'
)
RETURNING set_config('test.proposal_a_confirm', id::text, false);

INSERT INTO chat_proposals (org_id, job_id, action_type, payload, summary)
VALUES (
  current_setting('test.org_a')::uuid,
  current_setting('test.job_a')::uuid,
  'add_event',
  '{"event_type":"arrived","occurred_at":"2027-01-05T00:00:00Z","notes":"Org A rejection"}',
  'Org A rejection'
)
RETURNING set_config('test.proposal_a_reject', id::text, false);

INSERT INTO chat_proposals (org_id, job_id, action_type, payload, summary)
VALUES (
  current_setting('test.org_b')::uuid,
  current_setting('test.job_b')::uuid,
  'add_event',
  '{"event_type":"arrived","occurred_at":"2027-01-06T00:00:00Z","notes":"Org B proposal"}',
  'Org B event'
)
RETURNING set_config('test.proposal_b', id::text, false);

SELECT set_config(
  'test.org_b_reminders_before',
  (SELECT count(*)::text FROM reminders WHERE org_id = current_setting('test.org_b')::uuid),
  false
);

SET ROLE app_user;
SELECT set_config('app.org_id', current_setting('test.org_a'), false);
SELECT set_config(
  'app.user_id',
  (SELECT id::text FROM users WHERE org_id = current_setting('test.org_a')::uuid AND role = 'owner' ORDER BY email LIMIT 1),
  false
);
SET app.change_reason = '0008 permission checks';

DO $$
DECLARE
  v_org_a uuid := current_setting('test.org_a')::uuid;
  v_org_b uuid := current_setting('test.org_b')::uuid;
  v_job_a uuid := current_setting('test.job_a')::uuid;
  v_job_b uuid := current_setting('test.job_b')::uuid;
  v_proposal_confirm uuid := current_setting('test.proposal_a_confirm')::uuid;
  v_proposal_reject uuid := current_setting('test.proposal_a_reject')::uuid;
  v_proposal_b uuid := current_setting('test.proposal_b')::uuid;
  v_rejected boolean := false;
  v_rows integer;
  v_result jsonb;
BEGIN
  BEGIN
    PERFORM evaluate_reminders_base(v_org_b, now());
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM NOT LIKE '%current organization%' THEN RAISE; END IF;
    v_rejected := true;
  END;
  IF NOT v_rejected THEN
    RAISE EXCEPTION 'FAILED: base reminder evaluator accepted Org B while app.org_id is Org A';
  END IF;

  IF reminder_condition_active_documents(v_org_b, v_job_b, 'document_missing', now()) IS DISTINCT FROM false THEN
    RAISE EXCEPTION 'FAILED: document reminder helper exposed Org B data to Org A';
  END IF;

  PERFORM evaluate_reminders_base(v_org_a, now());
  IF reminder_condition_active_documents(v_org_a, v_job_a, 'document_missing', now()) IS DISTINCT FROM true THEN
    RAISE EXCEPTION 'FAILED: document reminder helper did not detect Org A missing documents';
  END IF;

  v_result := apply_chat_proposal(v_org_a, v_proposal_confirm,
    current_setting('app.user_id')::uuid);
  IF (SELECT status FROM chat_proposals WHERE id = v_proposal_confirm) IS DISTINCT FROM 'confirmed'
     OR NOT EXISTS (
       SELECT 1 FROM shipment_events
       WHERE org_id = v_org_a AND job_id = v_job_a
         AND event_type = 'arrived' AND notes = 'Org A proposal'
     ) THEN
    RAISE EXCEPTION 'FAILED: Org A proposal could not be confirmed';
  END IF;

  PERFORM reject_chat_proposal(v_org_a, v_proposal_reject,
    current_setting('app.user_id')::uuid, 'Rejected by test');
  IF (SELECT status FROM chat_proposals WHERE id = v_proposal_reject) IS DISTINCT FROM 'rejected' THEN
    RAISE EXCEPTION 'FAILED: Org A proposal could not be rejected';
  END IF;

  UPDATE chat_proposals
     SET status = 'rejected'
   WHERE org_id = v_org_b AND id = v_proposal_b;
  GET DIAGNOSTICS v_rows = ROW_COUNT;
  IF v_rows IS DISTINCT FROM 0 THEN
    RAISE EXCEPTION 'FAILED: Org A updated an Org B proposal';
  END IF;

  RAISE NOTICE 'ok: reminder helpers enforce tenant context and work within Org A';
  RAISE NOTICE 'ok: Org A proposals can be confirmed/rejected and Org B update affects zero rows';
END $$;

RESET ROLE;

DO $$
BEGIN
  IF (SELECT count(*) FROM reminders WHERE org_id = current_setting('test.org_b')::uuid)::text
       IS DISTINCT FROM current_setting('test.org_b_reminders_before') THEN
    RAISE EXCEPTION 'FAILED: Org B reminders changed during Org A reminder calls';
  END IF;
  IF (SELECT status FROM chat_proposals WHERE id = current_setting('test.proposal_b')::uuid)
       IS DISTINCT FROM 'pending' THEN
    RAISE EXCEPTION 'FAILED: Org B proposal status changed under Org A context';
  END IF;
  RAISE NOTICE 'ok: Org B reminders and proposal remain unchanged';
END $$;

RESET app.change_reason;
RESET app.user_id;
RESET app.org_id;
