BEGIN;

CREATE TABLE job_notes (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL,
  job_id uuid NOT NULL,
  note text NOT NULL CHECK (length(btrim(note)) BETWEEN 1 AND 2000),
  created_by uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id,id),
  FOREIGN KEY (org_id,job_id) REFERENCES jobs(org_id,id),
  FOREIGN KEY (org_id,created_by) REFERENCES users(org_id,id)
);
CREATE INDEX job_notes_job_idx ON job_notes(org_id,job_id,created_at DESC);
ALTER TABLE job_notes ENABLE ROW LEVEL SECURITY;
ALTER TABLE job_notes FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON job_notes
  USING (org_id=nullif(current_setting('app.org_id',true),'')::uuid)
  WITH CHECK (org_id=nullif(current_setting('app.org_id',true),'')::uuid);
CREATE TRIGGER audit_business_change AFTER INSERT OR UPDATE OR DELETE ON job_notes
  FOR EACH ROW EXECUTE FUNCTION audit_business_change();
CREATE TRIGGER job_notes_immutable BEFORE UPDATE OR DELETE ON job_notes
  FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
GRANT SELECT, INSERT ON job_notes TO app_user;

ALTER FUNCTION apply_chat_proposal(uuid,uuid,uuid) RENAME TO apply_chat_proposal_base;
CREATE FUNCTION apply_chat_proposal(p_org uuid,p_proposal_id uuid,p_user uuid) RETURNS jsonb AS $$
DECLARE
  p chat_proposals%ROWTYPE;
  new_id uuid;
  type_id uuid;
  target_id uuid;
  target_currency char(3);
  base_currency char(3);
  target_status text;
  amount_value numeric(18,4);
  fx numeric(18,8);
  answer jsonb;
BEGIN
  IF nullif(current_setting('app.org_id',true),'')::uuid IS DISTINCT FROM p_org
     OR nullif(current_setting('app.user_id',true),'')::uuid IS DISTINCT FROM p_user THEN
    RAISE EXCEPTION 'proposal context mismatch';
  END IF;
  SELECT * INTO p FROM chat_proposals WHERE org_id=p_org AND id=p_proposal_id FOR UPDATE;
  IF p.id IS NULL THEN RAISE EXCEPTION 'proposal not found'; END IF;
  IF p.status <> 'pending' THEN RETURN coalesce(p.result,jsonb_build_object('status',p.status)); END IF;
  IF p.action_type NOT IN ('add_charge','record_payment','add_note') THEN
    RETURN apply_chat_proposal_base(p_org,p_proposal_id,p_user);
  END IF;
  PERFORM 1 FROM jobs WHERE org_id=p_org AND id=p.job_id AND deleted_at IS NULL;
  IF NOT FOUND THEN RAISE EXCEPTION 'job not found'; END IF;
  IF p.action_type='add_note' THEN
    INSERT INTO job_notes(org_id,job_id,note,created_by)
    VALUES(p_org,p.job_id,p.payload->>'notes',p_user) RETURNING id INTO new_id;
    answer := jsonb_build_object('note_id',new_id);
  ELSIF p.action_type='add_charge' THEN
    SELECT id INTO type_id FROM charge_types WHERE org_id=p_org AND code=p.payload->>'charge_code' AND is_active;
    IF type_id IS NULL THEN RAISE EXCEPTION 'charge type not found'; END IF;
    amount_value := (p.payload->>'amount')::numeric;
    IF amount_value <= 0 THEN RAISE EXCEPTION 'invalid charge amount'; END IF;
    INSERT INTO job_charges(org_id,job_id,charge_type_id,side,description,quantity,unit_amount,amount,currency,status,created_by)
    VALUES(p_org,p.job_id,type_id,p.payload->>'side',p.payload->>'description',1,amount_value,round(amount_value,2),p.payload->>'currency','confirmed',p_user)
    RETURNING id INTO new_id;
    PERFORM lock_charge_exchange_rate(new_id,now());
    answer := jsonb_build_object('charge_id',new_id);
  ELSE
    amount_value := (p.payload->>'amount')::numeric;
    IF amount_value <= 0 THEN RAISE EXCEPTION 'invalid payment amount'; END IF;
    SELECT o.base_currency INTO base_currency FROM organizations o WHERE o.id=p_org;
    fx := CASE WHEN p.payload->>'currency'=base_currency THEN 1 ELSE (p.payload->>'exchange_rate_to_base')::numeric END;
    IF fx IS NULL OR fx <= 0 THEN RAISE EXCEPTION 'locked exchange rate required'; END IF;
    IF p.payload->>'direction'='received' THEN
      target_id := (p.payload->>'invoice_id')::uuid;
      SELECT currency,status INTO target_currency,target_status FROM invoices
        WHERE org_id=p_org AND job_id=p.job_id AND id=target_id FOR UPDATE;
      IF target_status IS DISTINCT FROM 'issued' OR target_currency IS DISTINCT FROM (p.payload->>'currency') THEN RAISE EXCEPTION 'invalid invoice'; END IF;
      INSERT INTO payments_received(org_id,invoice_id,currency,amount,exchange_rate_to_base,method,recorded_by,reason)
      VALUES(p_org,target_id,target_currency,amount_value,fx,p.payload->>'method',p_user,'Confirmed chat proposal') RETURNING id INTO new_id;
    ELSIF p.payload->>'direction'='made' THEN
      target_id := (p.payload->>'bill_id')::uuid;
      SELECT currency,status INTO target_currency,target_status FROM supplier_bills
        WHERE org_id=p_org AND job_id=p.job_id AND id=target_id FOR UPDATE;
      IF target_status IS NULL OR target_status='void' OR target_currency IS DISTINCT FROM (p.payload->>'currency') THEN RAISE EXCEPTION 'invalid supplier bill'; END IF;
      INSERT INTO payments_made(org_id,bill_id,currency,amount,exchange_rate_to_base,method,recorded_by,reason)
      VALUES(p_org,target_id,target_currency,amount_value,fx,p.payload->>'method',p_user,'Confirmed chat proposal') RETURNING id INTO new_id;
      UPDATE supplier_bills SET status=CASE WHEN (SELECT balance FROM bill_balance WHERE org_id=p_org AND bill_id=target_id)=0 THEN 'paid' ELSE 'part_paid' END
        WHERE org_id=p_org AND id=target_id;
    ELSE RAISE EXCEPTION 'invalid payment direction'; END IF;
    PERFORM sync_job_financial_status(p_org,p.job_id);
    answer := jsonb_build_object('payment_id',new_id);
  END IF;
  UPDATE chat_proposals SET status='confirmed',decided_by=p_user,decided_at=now(),result=answer WHERE org_id=p_org AND id=p.id;
  RETURN answer;
END $$ LANGUAGE plpgsql SECURITY INVOKER SET search_path=public;
REVOKE EXECUTE ON FUNCTION apply_chat_proposal(uuid,uuid,uuid), apply_chat_proposal_base(uuid,uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION apply_chat_proposal(uuid,uuid,uuid) TO app_user;
COMMIT;
