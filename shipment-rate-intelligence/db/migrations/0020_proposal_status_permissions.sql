-- Issue #5: only the confirm, reject and expire functions may change chat proposal status.
-- Direct UPDATE of status columns by app_user is removed. The functions run with the
-- owner's rights (SECURITY DEFINER) and each checks the caller's organization itself.

BEGIN;

REVOKE UPDATE (status, decided_by, decided_at, result, error) ON chat_proposals FROM app_user;

CREATE OR REPLACE FUNCTION reject_chat_proposal(p_org uuid, p_proposal_id uuid, p_user uuid, p_reason text DEFAULT NULL)
RETURNS void AS $$
BEGIN
  IF nullif(current_setting('app.org_id', true), '')::uuid IS DISTINCT FROM p_org THEN
    RAISE EXCEPTION 'proposal organization does not match app.org_id';
  END IF;
  UPDATE chat_proposals SET status='rejected', decided_by=p_user, decided_at=now(), error=p_reason
   WHERE org_id=p_org AND id=p_proposal_id AND status='pending';
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public;

CREATE OR REPLACE FUNCTION expire_chat_proposals(p_org uuid, p_before timestamptz)
RETURNS integer AS $$
DECLARE n integer;
BEGIN
  IF nullif(current_setting('app.org_id', true), '')::uuid IS DISTINCT FROM p_org THEN
    RAISE EXCEPTION 'proposal organization does not match app.org_id';
  END IF;
  UPDATE chat_proposals SET status='expired', decided_at=now()
   WHERE org_id=p_org AND status='pending' AND proposed_at < p_before;
  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public;

ALTER FUNCTION apply_chat_proposal(uuid, uuid, uuid) SECURITY DEFINER SET search_path = public;

GRANT EXECUTE ON FUNCTION apply_chat_proposal(uuid, uuid, uuid),
  reject_chat_proposal(uuid, uuid, uuid, text), expire_chat_proposals(uuid, timestamptz) TO app_user;

COMMIT;
