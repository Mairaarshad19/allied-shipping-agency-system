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
INSERT INTO invoices (org_id, job_id, client_id, status, currency, base_currency, fx_rate, fx_source,
                      fx_locked_at, snapshot, issue_date, due_date)
VALUES
 ('cccccccc-0000-0000-0000-000000000003', 'cccccccc-3333-0000-0000-000000000003',
  'cccccccc-2222-0000-0000-000000000003', 'draft', 'PKR', 'PKR', 1, 'identity', now(), '{}', current_date, current_date + 30),
 ('cccccccc-0000-0000-0000-000000000003', 'cccccccc-3333-0000-0000-000000000003',
  'cccccccc-2222-0000-0000-000000000003', 'draft', 'PKR', 'PKR', 1, 'identity', now(), '{}', current_date, current_date + 30);
DO $$ BEGIN
  IF (SELECT count(*) FROM invoices WHERE job_id = 'cccccccc-3333-0000-0000-000000000003') <> 2 THEN
    RAISE EXCEPTION 'FAILED: multiple invoices per job were not allowed';
  END IF;
  IF EXISTS (SELECT 1 FROM invoices WHERE invoice_number NOT LIKE 'ASA-INV-%') THEN
    RAISE EXCEPTION 'FAILED: invoice number prefix/counter is wrong';
  END IF;
  RAISE NOTICE 'ok: multiple invoices have organization invoice numbers';
END $$;
SELECT id INTO TEMP TABLE test_invoice FROM invoices
 WHERE job_id = 'cccccccc-3333-0000-0000-000000000003' ORDER BY created_at LIMIT 1;
INSERT INTO invoice_lines (org_id, invoice_id, line_no, description, quantity, unit_price, tax_amount)
VALUES ('cccccccc-0000-0000-0000-000000000003', (SELECT id FROM test_invoice), 1, 'Freight', 1, 1000, 100);
UPDATE invoices SET status = 'issued' WHERE id = (SELECT id FROM test_invoice);
SELECT pg_temp.expect_fail('issued invoice cannot be edited', $$
  UPDATE invoices SET total = 1 WHERE id = (SELECT id FROM test_invoice)$$);
INSERT INTO payments_received (org_id, invoice_id, currency, amount, method)
VALUES ('cccccccc-0000-0000-0000-000000000003', (SELECT id FROM test_invoice), 'PKR', 440, 'bank');
INSERT INTO payments_received (org_id, invoice_id, currency, amount, method)
VALUES ('cccccccc-0000-0000-0000-000000000003', (SELECT id FROM test_invoice), 'PKR', 660, 'bank');
DO $$ BEGIN
  IF (SELECT balance FROM invoice_balance WHERE invoice_id = (SELECT id FROM test_invoice)) IS DISTINCT FROM 0 THEN
    RAISE EXCEPTION 'FAILED: partial payments did not settle exact invoice total';
  END IF;
  RAISE NOTICE 'ok: partial payments settle exact invoice balances';
END $$;
SELECT pg_temp.expect_fail('invoice overpayment rejected', $$
  INSERT INTO payments_received (org_id, invoice_id, currency, amount, method)
  VALUES ('cccccccc-0000-0000-0000-000000000003', (SELECT id FROM test_invoice), 'PKR', 1, 'bank')$$);
SELECT pg_temp.expect_fail('payment delete blocked', $$
  DELETE FROM payments_received WHERE invoice_id = (SELECT id FROM test_invoice)$$);
SELECT sync_job_financial_status('cccccccc-0000-0000-0000-000000000003', 'cccccccc-3333-0000-0000-000000000003');
DO $$ BEGIN
  IF (SELECT financial_status FROM jobs WHERE id = 'cccccccc-3333-0000-0000-000000000003') IS DISTINCT FROM 'paid' THEN
    RAISE EXCEPTION 'FAILED: financial status sync did not mark paid';
  END IF;
  RAISE NOTICE 'ok: explicit financial status sync marks paid';
END $$;
SET ROLE app_user;
DO $$ BEGIN
  IF (SELECT count(*) FROM invoices
      WHERE org_id = 'cccccccc-0000-0000-0000-000000000003') IS DISTINCT FROM 2
     OR (SELECT count(*) FROM invoices
         WHERE org_id = 'dddddddd-0000-0000-0000-000000000004') IS DISTINCT FROM 0 THEN
    RAISE EXCEPTION 'FAILED: invoice RLS tenant visibility is wrong';
  END IF;
  RAISE NOTICE 'ok: invoice RLS shows tenant C invoices and hides tenant D invoices';
END $$;
RESET ROLE;
RESET app.org_id;
DROP TABLE test_invoice;
