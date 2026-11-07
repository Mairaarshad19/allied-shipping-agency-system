-- 0006_finance.sql
-- Multi-invoice finance, supplier bills, payments, balances, and status sync.

BEGIN;

DROP INDEX IF EXISTS invoices_one_live_per_job;
ALTER TABLE invoices DROP CONSTRAINT IF EXISTS invoices_status_check;
ALTER TABLE invoices ADD CONSTRAINT invoices_status_check
  CHECK (status IN ('draft', 'issued', 'void'));
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS client_id uuid;
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS revision_no int NOT NULL DEFAULT 1;
ALTER TABLE invoices ALTER COLUMN subtotal SET DEFAULT 0;
ALTER TABLE invoices ALTER COLUMN tax_total SET DEFAULT 0;
ALTER TABLE invoices ALTER COLUMN total SET DEFAULT 0;
UPDATE invoices SET client_id = j.client_id
  FROM jobs j WHERE j.org_id = invoices.org_id AND j.id = invoices.job_id
    AND invoices.client_id IS NULL;
ALTER TABLE invoices ALTER COLUMN client_id SET NOT NULL;
ALTER TABLE invoices ADD CONSTRAINT invoices_client_fk
  FOREIGN KEY (org_id, client_id) REFERENCES parties (org_id, id);
CREATE INDEX invoices_job_idx ON invoices (org_id, job_id, created_at DESC);
CREATE INDEX invoices_client_idx ON invoices (org_id, client_id, status);

DROP TRIGGER IF EXISTS invoices_immutable ON invoices;
CREATE OR REPLACE FUNCTION invoices_protect() RETURNS trigger AS $$
BEGIN
  IF OLD.status = 'issued' AND (
    NEW.invoice_number IS DISTINCT FROM OLD.invoice_number
    OR NEW.job_id IS DISTINCT FROM OLD.job_id
    OR NEW.client_id IS DISTINCT FROM OLD.client_id
    OR NEW.currency IS DISTINCT FROM OLD.currency
    OR NEW.fx_rate IS DISTINCT FROM OLD.fx_rate
    OR NEW.subtotal IS DISTINCT FROM OLD.subtotal
    OR NEW.tax_total IS DISTINCT FROM OLD.tax_total
    OR NEW.total IS DISTINCT FROM OLD.total
    OR NEW.snapshot IS DISTINCT FROM OLD.snapshot
    OR NEW.revision_no IS DISTINCT FROM OLD.revision_no
  ) THEN
    RAISE EXCEPTION 'issued invoice % is immutable; void it and issue a new revision',
      OLD.invoice_number USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER invoices_immutable BEFORE UPDATE ON invoices
  FOR EACH ROW EXECUTE FUNCTION invoices_protect();

CREATE OR REPLACE FUNCTION finance_invoice_defaults() RETURNS trigger AS $$
DECLARE
  prefix text;
  timezone_name text;
  invoice_year int;
BEGIN
  IF NEW.client_id IS NULL THEN
    SELECT client_id INTO NEW.client_id
      FROM jobs WHERE org_id = NEW.org_id AND id = NEW.job_id;
  END IF;
  IF NEW.invoice_number IS NULL OR btrim(NEW.invoice_number) = '' THEN
    SELECT job_prefix || '-' || invoice_prefix, timezone INTO prefix, timezone_name
      FROM organizations WHERE id = NEW.org_id;
    invoice_year := extract(year FROM coalesce(NEW.issue_date, current_date)::timestamp
                            AT TIME ZONE coalesce(timezone_name, 'UTC'))::int;
    NEW.invoice_number := prefix || '-' || invoice_year::text || '-' ||
      lpad(next_counter(NEW.org_id, 'invoice_number:' || invoice_year::text)::text, 4, '0');
  END IF;
  IF NEW.status = 'issued' AND NEW.issue_date IS NULL THEN
    NEW.issue_date := current_date;
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER invoices_defaults BEFORE INSERT ON invoices
  FOR EACH ROW EXECUTE FUNCTION finance_invoice_defaults();

ALTER TABLE invoice_lines ADD COLUMN IF NOT EXISTS job_charge_id uuid;
ALTER TABLE invoice_lines ADD COLUMN IF NOT EXISTS tax_amount numeric(18,4) NOT NULL DEFAULT 0;
ALTER TABLE invoice_lines ADD CONSTRAINT invoice_lines_tax_check CHECK (tax_amount >= 0);
ALTER TABLE invoice_lines ADD CONSTRAINT invoice_lines_charge_fk
  FOREIGN KEY (org_id, job_charge_id) REFERENCES job_charges (org_id, id);
CREATE UNIQUE INDEX invoice_lines_charge_once_uq
  ON invoice_lines (org_id, job_charge_id) WHERE job_charge_id IS NOT NULL;

CREATE OR REPLACE FUNCTION invoice_line_validate() RETURNS trigger AS $$
DECLARE
  invoice_status text;
  charge_status text;
  charge_side text;
  charge_job uuid;
BEGIN
  SELECT status INTO invoice_status FROM invoices
   WHERE org_id = NEW.org_id AND id = NEW.invoice_id;
  IF invoice_status = 'issued' THEN
    RAISE EXCEPTION 'issued invoice lines are immutable';
  END IF;
  IF NEW.job_charge_id IS NOT NULL THEN
    SELECT status, side, job_id INTO charge_status, charge_side, charge_job
      FROM job_charges WHERE org_id = NEW.org_id AND id = NEW.job_charge_id;
    IF charge_status IS DISTINCT FROM 'confirmed' OR charge_side IS DISTINCT FROM 'sell'
       OR charge_job IS DISTINCT FROM (SELECT job_id FROM invoices WHERE org_id = NEW.org_id AND id = NEW.invoice_id) THEN
      RAISE EXCEPTION 'only confirmed sell charges for the invoice job can be invoiced';
    END IF;
  END IF;
  NEW.amount := round(NEW.quantity * NEW.unit_price, 4);
  RETURN NEW;
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS invoice_lines_validate ON invoice_lines;
CREATE TRIGGER invoice_lines_validate BEFORE INSERT OR UPDATE ON invoice_lines
  FOR EACH ROW EXECUTE FUNCTION invoice_line_validate();

CREATE OR REPLACE FUNCTION invoice_lines_recalculate() RETURNS trigger AS $$
DECLARE
  target_invoice uuid;
BEGIN
  target_invoice := coalesce(NEW.invoice_id, OLD.invoice_id);
  UPDATE invoices i
     SET subtotal = coalesce((SELECT sum(l.amount) FROM invoice_lines l
                               WHERE l.org_id = i.org_id AND l.invoice_id = i.id), 0),
         tax_total = coalesce((SELECT sum(l.tax_amount) FROM invoice_lines l
                                WHERE l.org_id = i.org_id AND l.invoice_id = i.id), 0),
         total = coalesce((SELECT sum(l.amount + l.tax_amount) FROM invoice_lines l
                            WHERE l.org_id = i.org_id AND l.invoice_id = i.id), 0)
   WHERE i.id = target_invoice AND i.status = 'draft';
  RETURN coalesce(NEW, OLD);
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS invoice_lines_recalculate ON invoice_lines;
CREATE TRIGGER invoice_lines_recalculate AFTER INSERT OR UPDATE OR DELETE ON invoice_lines
  FOR EACH ROW EXECUTE FUNCTION invoice_lines_recalculate();

CREATE TABLE supplier_bills (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id         uuid NOT NULL,
  job_id         uuid NOT NULL,
  supplier_id    uuid NOT NULL,
  bill_number    text NOT NULL,
  currency       char(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  amount         numeric(18,4) NOT NULL DEFAULT 0 CHECK (amount >= 0),
  due_date       date,
  status         text NOT NULL DEFAULT 'open' CHECK (status IN ('open','part_paid','paid','void')),
  created_at     timestamptz NOT NULL DEFAULT now(),
  updated_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id),
  UNIQUE (org_id, supplier_id, bill_number),
  FOREIGN KEY (org_id, job_id) REFERENCES jobs (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, supplier_id) REFERENCES parties (org_id, id) ON DELETE RESTRICT
);
CREATE INDEX supplier_bills_job_idx ON supplier_bills (org_id, job_id, status);
CREATE TRIGGER supplier_bills_updated BEFORE UPDATE ON supplier_bills
  FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE supplier_bill_lines (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id         uuid NOT NULL,
  bill_id        uuid NOT NULL,
  job_charge_id  uuid,
  description    text NOT NULL,
  quantity       numeric(18,4) NOT NULL DEFAULT 1 CHECK (quantity > 0),
  unit_price     numeric(18,4) NOT NULL CHECK (unit_price >= 0),
  amount         numeric(18,4) NOT NULL DEFAULT 0,
  UNIQUE (org_id, id),
  FOREIGN KEY (org_id, bill_id) REFERENCES supplier_bills (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, job_charge_id) REFERENCES job_charges (org_id, id)
);
CREATE UNIQUE INDEX supplier_bill_lines_charge_once_uq
  ON supplier_bill_lines (org_id, job_charge_id) WHERE job_charge_id IS NOT NULL;

CREATE OR REPLACE FUNCTION supplier_bill_line_defaults() RETURNS trigger AS $$
BEGIN
  NEW.amount := round(NEW.quantity * NEW.unit_price, 4);
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER supplier_bill_line_defaults BEFORE INSERT OR UPDATE ON supplier_bill_lines
  FOR EACH ROW EXECUTE FUNCTION supplier_bill_line_defaults();

CREATE OR REPLACE FUNCTION supplier_bill_recalculate() RETURNS trigger AS $$
BEGIN
  UPDATE supplier_bills b
     SET amount = coalesce((SELECT sum(l.amount) FROM supplier_bill_lines l
                             WHERE l.org_id = b.org_id AND l.bill_id = b.id), 0)
   WHERE b.org_id = coalesce(NEW.org_id, OLD.org_id)
     AND b.id = coalesce(NEW.bill_id, OLD.bill_id);
  RETURN coalesce(NEW, OLD);
END $$ LANGUAGE plpgsql;
CREATE TRIGGER supplier_bill_recalculate AFTER INSERT OR UPDATE OR DELETE ON supplier_bill_lines
  FOR EACH ROW EXECUTE FUNCTION supplier_bill_recalculate();

CREATE TABLE payments_received (
  id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id                uuid NOT NULL,
  invoice_id            uuid NOT NULL,
  currency              char(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  amount                numeric(18,4) NOT NULL CHECK (amount <> 0),
  exchange_rate_to_base numeric(18,8),
  amount_base           numeric(18,4),
  method                text NOT NULL,
  reference             text,
  paid_at               timestamptz NOT NULL DEFAULT now(),
  recorded_by           uuid,
  reason                text,
  created_at            timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id),
  FOREIGN KEY (org_id, invoice_id) REFERENCES invoices (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, recorded_by) REFERENCES users (org_id, id)
);
CREATE TABLE payments_made (
  id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id                uuid NOT NULL,
  bill_id               uuid NOT NULL,
  currency              char(3) NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
  amount                numeric(18,4) NOT NULL CHECK (amount <> 0),
  exchange_rate_to_base numeric(18,8),
  amount_base           numeric(18,4),
  method                text NOT NULL,
  reference             text,
  paid_at               timestamptz NOT NULL DEFAULT now(),
  recorded_by           uuid,
  reason                text,
  created_at            timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id),
  FOREIGN KEY (org_id, bill_id) REFERENCES supplier_bills (org_id, id) ON DELETE RESTRICT,
  FOREIGN KEY (org_id, recorded_by) REFERENCES users (org_id, id)
);
CREATE INDEX payments_received_invoice_idx ON payments_received (org_id, invoice_id, paid_at);
CREATE INDEX payments_made_bill_idx ON payments_made (org_id, bill_id, paid_at);

CREATE OR REPLACE FUNCTION finance_payment_validate() RETURNS trigger AS $$
DECLARE
  base_currency char(3);
  target_currency char(3);
  target_total numeric(18,4);
  already_paid numeric(18,4);
BEGIN
  SELECT o.base_currency INTO base_currency FROM organizations o WHERE o.id = NEW.org_id;
  IF TG_TABLE_NAME = 'payments_received' THEN
    SELECT currency, total INTO target_currency, target_total
      FROM invoices WHERE org_id = NEW.org_id AND id = NEW.invoice_id;
    SELECT coalesce(sum(amount), 0) INTO already_paid FROM payments_received
      WHERE org_id = NEW.org_id AND invoice_id = NEW.invoice_id;
  ELSE
    SELECT currency, amount INTO target_currency, target_total
      FROM supplier_bills WHERE org_id = NEW.org_id AND id = NEW.bill_id;
    SELECT coalesce(sum(amount), 0) INTO already_paid FROM payments_made
      WHERE org_id = NEW.org_id AND bill_id = NEW.bill_id;
  END IF;
  IF NEW.currency IS DISTINCT FROM target_currency THEN
    RAISE EXCEPTION 'payment currency must match the receivable or bill currency';
  END IF;
  IF target_currency = base_currency THEN
    NEW.exchange_rate_to_base := 1;
  ELSIF NEW.exchange_rate_to_base IS NULL THEN
    NEW.amount_base := NULL;
  END IF;
  IF NEW.exchange_rate_to_base IS NOT NULL THEN
    NEW.amount_base := round(NEW.amount * NEW.exchange_rate_to_base, 4);
  END IF;
  IF already_paid + NEW.amount > target_total THEN
    RAISE EXCEPTION 'payment would overpay the balance';
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER payments_received_validate BEFORE INSERT ON payments_received
  FOR EACH ROW EXECUTE FUNCTION finance_payment_validate();
CREATE TRIGGER payments_made_validate BEFORE INSERT ON payments_made
  FOR EACH ROW EXECUTE FUNCTION finance_payment_validate();
CREATE TRIGGER payments_received_no_mutation BEFORE UPDATE OR DELETE ON payments_received
  FOR EACH ROW EXECUTE FUNCTION forbid_mutation();
CREATE TRIGGER payments_made_no_mutation BEFORE UPDATE OR DELETE ON payments_made
  FOR EACH ROW EXECUTE FUNCTION forbid_mutation();

CREATE VIEW invoice_balance WITH (security_invoker = true) AS
SELECT i.org_id, i.id AS invoice_id, i.job_id, i.client_id, i.currency, i.total,
       coalesce(sum(p.amount), 0)::numeric(18,4) AS paid,
       (i.total - coalesce(sum(p.amount), 0))::numeric(18,4) AS balance
  FROM invoices i LEFT JOIN payments_received p
    ON p.org_id = i.org_id AND p.invoice_id = i.id
 GROUP BY i.org_id, i.id, i.job_id, i.client_id, i.currency, i.total;

CREATE VIEW bill_balance WITH (security_invoker = true) AS
SELECT b.org_id, b.id AS bill_id, b.job_id, b.supplier_id, b.currency, b.amount,
       coalesce(sum(p.amount), 0)::numeric(18,4) AS paid,
       (b.amount - coalesce(sum(p.amount), 0))::numeric(18,4) AS balance
  FROM supplier_bills b LEFT JOIN payments_made p
    ON p.org_id = b.org_id AND p.bill_id = b.id
 GROUP BY b.org_id, b.id, b.job_id, b.supplier_id, b.currency, b.amount;

CREATE VIEW job_outstanding WITH (security_invoker = true) AS
SELECT j.org_id, j.id AS job_id,
       coalesce(sum(CASE WHEN i.currency = o.base_currency THEN ib.balance
                         WHEN ib.balance IS NOT NULL THEN ib.balance * i.fx_rate END), 0)::numeric(18,4) AS receivable_base,
       coalesce((SELECT sum(CASE WHEN b.currency = o.base_currency THEN bb.balance END)
                   FROM bill_balance bb JOIN supplier_bills b ON b.org_id = bb.org_id AND b.id = bb.bill_id
                  WHERE bb.org_id = j.org_id AND bb.job_id = j.id), 0)::numeric(18,4) AS payable_base
  FROM jobs j JOIN organizations o ON o.id = j.org_id
  LEFT JOIN invoice_balance ib ON ib.org_id = j.org_id AND ib.job_id = j.id
  LEFT JOIN invoices i ON i.org_id = ib.org_id AND i.id = ib.invoice_id
 GROUP BY j.org_id, j.id, o.base_currency;

CREATE VIEW client_outstanding WITH (security_invoker = true) AS
SELECT i.org_id, i.client_id,
       sum(ib.balance)::numeric(18,4) AS outstanding,
       sum(CASE WHEN i.due_date < (now() AT TIME ZONE o.timezone)::date
                THEN ib.balance ELSE 0 END)::numeric(18,4) AS overdue,
       coalesce(max(CASE WHEN i.due_date < (now() AT TIME ZONE o.timezone)::date
                         THEN (now() AT TIME ZONE o.timezone)::date - i.due_date ELSE 0 END), 0) AS days_overdue
  FROM invoice_balance ib JOIN invoices i ON i.org_id = ib.org_id AND i.id = ib.invoice_id
  JOIN organizations o ON o.id = i.org_id
 WHERE i.status = 'issued' AND ib.balance > 0
 GROUP BY i.org_id, i.client_id;

CREATE OR REPLACE FUNCTION sync_job_financial_status(p_org uuid, p_job_id uuid DEFAULT NULL) RETURNS integer AS $$
DECLARE
  changed integer;
BEGIN
  UPDATE jobs j SET financial_status = CASE
    WHEN EXISTS (SELECT 1 FROM invoice_balance b JOIN invoices i ON i.org_id = b.org_id AND i.id = b.invoice_id
                 WHERE b.org_id = j.org_id AND b.job_id = j.id AND i.status = 'issued' AND b.balance > 0
                   AND i.due_date < (now() AT TIME ZONE o.timezone)::date) THEN 'overdue'
    WHEN coalesce((SELECT sum(b.balance) FROM invoice_balance b JOIN invoices i ON i.org_id = b.org_id AND i.id = b.invoice_id
                    WHERE b.org_id = j.org_id AND b.job_id = j.id AND i.status = 'issued'), 0) = 0
      AND EXISTS (SELECT 1 FROM invoices i WHERE i.org_id = j.org_id AND i.job_id = j.id AND i.status = 'issued') THEN 'paid'
    WHEN EXISTS (SELECT 1 FROM invoice_balance b JOIN invoices i ON i.org_id = b.org_id AND i.id = b.invoice_id
                 WHERE b.org_id = j.org_id AND b.job_id = j.id AND i.status = 'issued' AND b.paid > 0) THEN 'partly_paid'
    WHEN EXISTS (SELECT 1 FROM invoices i WHERE i.org_id = j.org_id AND i.job_id = j.id AND i.status = 'issued') THEN 'invoiced'
    ELSE 'not_invoiced' END
    FROM organizations o WHERE j.org_id = p_org AND (p_job_id IS NULL OR j.id = p_job_id);
  GET DIAGNOSTICS changed = ROW_COUNT;
  RETURN changed;
END $$ LANGUAGE plpgsql SECURITY INVOKER SET search_path = public;
REVOKE EXECUTE ON FUNCTION sync_job_financial_status(uuid, uuid) FROM PUBLIC;

ALTER FUNCTION reminder_condition_active(uuid, uuid, text, timestamptz)
  RENAME TO reminder_condition_active_documents;
CREATE OR REPLACE FUNCTION reminder_condition_active(
  p_org uuid, p_job_id uuid, p_rule_code text, p_now timestamptz
) RETURNS boolean AS $$
BEGIN
  IF p_rule_code = 'invoice_overdue' THEN
    RETURN EXISTS (SELECT 1 FROM invoice_balance b JOIN invoices i ON i.org_id = b.org_id AND i.id = b.invoice_id
                   WHERE b.org_id = p_org AND b.job_id = p_job_id AND i.status = 'issued'
                     AND b.balance > 0 AND i.due_date < (p_now AT TIME ZONE (SELECT timezone FROM organizations WHERE id = p_org))::date);
  ELSIF p_rule_code = 'bill_overdue' THEN
    RETURN EXISTS (SELECT 1 FROM bill_balance b WHERE b.org_id = p_org AND b.job_id = p_job_id
                     AND b.balance > 0 AND (SELECT due_date FROM supplier_bills WHERE org_id = b.org_id AND id = b.bill_id) < (p_now AT TIME ZONE (SELECT timezone FROM organizations WHERE id = p_org))::date);
  ELSIF p_rule_code = 'payment_partial_stale' THEN
    RETURN EXISTS (SELECT 1 FROM invoice_balance b JOIN invoices i ON i.org_id = b.org_id AND i.id = b.invoice_id
                   WHERE b.org_id = p_org AND b.job_id = p_job_id AND b.paid > 0 AND b.balance > 0
                     AND i.created_at + make_interval(days => coalesce(((SELECT params FROM reminder_rules WHERE org_id = p_org AND code = p_rule_code)->>'days')::int, 7)) <= p_now);
  ELSIF p_rule_code = 'invoice_draft_old' THEN
    RETURN EXISTS (SELECT 1 FROM invoices i WHERE i.org_id = p_org AND i.job_id = p_job_id AND i.status = 'draft'
      AND i.created_at + make_interval(days => coalesce(((SELECT params FROM reminder_rules WHERE org_id = p_org AND code = p_rule_code)->>'days')::int, 3)) <= p_now);
  END IF;
  RETURN reminder_condition_active_documents(p_org, p_job_id, p_rule_code, p_now);
END $$ LANGUAGE plpgsql SECURITY INVOKER SET search_path = public;
REVOKE EXECUTE ON FUNCTION reminder_condition_active(uuid, uuid, text, timestamptz) FROM PUBLIC;

ALTER FUNCTION evaluate_reminders(uuid, timestamptz) RENAME TO evaluate_reminders_documents;
CREATE OR REPLACE FUNCTION evaluate_reminders(p_org uuid, p_now timestamptz) RETURNS integer AS $$
DECLARE
  rule_row record;
  job_row record;
  created_count integer;
  reminder_key text;
BEGIN
  created_count := evaluate_reminders_documents(p_org, p_now);
  FOR rule_row IN SELECT * FROM reminder_rules
    WHERE org_id = p_org AND enabled
      AND code IN ('invoice_overdue','bill_overdue','payment_partial_stale','invoice_draft_old')
  LOOP
    FOR job_row IN SELECT id, job_number FROM jobs WHERE org_id = p_org AND deleted_at IS NULL LOOP
      IF reminder_condition_active(p_org, job_row.id, rule_row.code, p_now) THEN
        reminder_key := rule_row.code || ':' || job_row.id::text;
        INSERT INTO reminders (org_id, job_id, rule_code, message, severity, due_at, dedupe_key)
        VALUES (p_org, job_row.id, rule_row.code, replace(rule_row.code, '_', ' ') || ' for ' || job_row.job_number,
                'warn', p_now, reminder_key)
        ON CONFLICT (org_id, dedupe_key) DO NOTHING;
        IF FOUND THEN created_count := created_count + 1; END IF;
      END IF;
    END LOOP;
  END LOOP;
  FOR rule_row IN SELECT * FROM reminders WHERE org_id = p_org AND status = 'open'
    AND rule_code IN ('invoice_overdue','bill_overdue','payment_partial_stale','invoice_draft_old')
  LOOP
    IF NOT reminder_condition_active(p_org, rule_row.job_id, rule_row.rule_code, p_now) THEN
      UPDATE reminders SET status = 'done', resolved_at = p_now WHERE id = rule_row.id;
    END IF;
  END LOOP;
  RETURN created_count;
END $$ LANGUAGE plpgsql SECURITY INVOKER SET search_path = public;
REVOKE EXECUTE ON FUNCTION evaluate_reminders(uuid, timestamptz) FROM PUBLIC;

INSERT INTO reminder_rules (org_id, code, params)
SELECT id, 'invoice_overdue', '{}'::jsonb FROM organizations
ON CONFLICT (org_id, code) DO NOTHING;
INSERT INTO reminder_rules (org_id, code, params)
SELECT id, 'bill_overdue', '{}'::jsonb FROM organizations
ON CONFLICT (org_id, code) DO NOTHING;
INSERT INTO reminder_rules (org_id, code, params)
SELECT id, 'payment_partial_stale', '{"days": 7}'::jsonb FROM organizations
ON CONFLICT (org_id, code) DO NOTHING;
INSERT INTO reminder_rules (org_id, code, params)
SELECT id, 'invoice_draft_old', '{"days": 3}'::jsonb FROM organizations
ON CONFLICT (org_id, code) DO NOTHING;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['supplier_bills','supplier_bill_lines','payments_received','payments_made'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (org_id = nullif(current_setting(''app.org_id'', true), '''')::uuid) WITH CHECK (org_id = nullif(current_setting(''app.org_id'', true), '''')::uuid)', t);
  END LOOP;
END $$;

REVOKE DELETE ON invoice_lines FROM app_user;
GRANT SELECT, INSERT, UPDATE ON supplier_bills, supplier_bill_lines TO app_user;
GRANT SELECT, INSERT ON payments_received, payments_made TO app_user;
GRANT SELECT ON invoice_balance, bill_balance, job_outstanding, client_outstanding TO app_user;
GRANT EXECUTE ON FUNCTION sync_job_financial_status(uuid, uuid), evaluate_reminders(uuid, timestamptz) TO app_user;

COMMIT;
