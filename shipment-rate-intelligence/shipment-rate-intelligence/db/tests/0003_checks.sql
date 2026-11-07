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

SELECT seed_default_charge_types('cccccccc-0000-0000-0000-000000000003');

DO $$ BEGIN
  IF (SELECT count(*) FROM charge_types
      WHERE org_id = 'cccccccc-0000-0000-0000-000000000003') < 7 THEN
    RAISE EXCEPTION 'FAILED: default charge types were not seeded';
  END IF;
  RAISE NOTICE 'ok: default charge types are seeded and configurable';
END $$;

INSERT INTO exchange_rates (base, quote, rate, source, fetched_at) VALUES
  ('PKR', 'USD', 280.50, 'test', '2026-01-01 00:00:00+00');

SELECT id INTO TEMP TABLE test_charge_type FROM charge_types
 WHERE org_id = 'cccccccc-0000-0000-0000-000000000003' AND code = 'OCEAN_FREIGHT';

SELECT pg_temp.expect_fail('wrong charge amount rejected', $$
  INSERT INTO job_charges (org_id, job_id, charge_type_id, side, quantity, unit_amount, amount, currency)
  SELECT 'cccccccc-0000-0000-0000-000000000003', 'cccccccc-3333-0000-0000-000000000003', id, 'buy', 2, 10, 25, 'PKR'
    FROM test_charge_type$$);

INSERT INTO job_charges (id, org_id, job_id, charge_type_id, side, party_id, quantity, unit_amount, amount, currency, status)
SELECT 'cccccccc-4444-0000-0000-000000000003', 'cccccccc-0000-0000-0000-000000000003',
       'cccccccc-3333-0000-0000-000000000003', id, 'buy',
       'cccccccc-2222-0000-0000-000000000004', 1, 50, 50, 'USD', 'confirmed'
  FROM test_charge_type;

INSERT INTO job_charges (id, org_id, job_id, charge_type_id, side, quantity, unit_amount, amount, currency, status)
SELECT 'cccccccc-4444-0000-0000-000000000004', 'cccccccc-0000-0000-0000-000000000003',
       'cccccccc-3333-0000-0000-000000000003', id, 'buy', 1, 1000, 1000, 'PKR', 'confirmed'
  FROM test_charge_type;

INSERT INTO job_charges (id, org_id, job_id, charge_type_id, side, quantity, unit_amount, amount, currency, status)
SELECT 'cccccccc-4444-0000-0000-000000000005', 'cccccccc-0000-0000-0000-000000000003',
       'cccccccc-3333-0000-0000-000000000003', id, 'sell', 1, 100, 100, 'USD', 'confirmed'
  FROM test_charge_type;

INSERT INTO job_charges (id, org_id, job_id, charge_type_id, side, quantity, unit_amount, amount, currency, status)
SELECT 'cccccccc-4444-0000-0000-000000000006', 'cccccccc-0000-0000-0000-000000000003',
       'cccccccc-3333-0000-0000-000000000003', id, 'sell', 1, 5000, 5000, 'PKR', 'confirmed'
  FROM test_charge_type;

INSERT INTO job_charges (id, org_id, job_id, charge_type_id, side, quantity, unit_amount, amount, currency, status)
SELECT 'cccccccc-4444-0000-0000-000000000007', 'cccccccc-0000-0000-0000-000000000003',
       'cccccccc-3333-0000-0000-000000000003', id, 'sell', 1, 5, 5, 'USD', 'estimate'
  FROM test_charge_type;

SET app.org_id = 'cccccccc-0000-0000-0000-000000000003';
SELECT pg_temp.expect_fail('cross-tenant charge party link rejected', $$
  INSERT INTO job_charges (org_id, job_id, charge_type_id, party_id, side, quantity, unit_amount, amount, currency)
  SELECT 'cccccccc-0000-0000-0000-000000000003', 'cccccccc-3333-0000-0000-000000000003', id,
         'dddddddd-2222-0000-0000-000000000004', 'buy', 1, 1, 1, 'PKR'
    FROM test_charge_type$$);

SELECT pg_temp.expect_fail('charge delete blocked', $$
  DELETE FROM job_charges WHERE id = 'cccccccc-4444-0000-0000-000000000003'$$);

DO $$ BEGIN
  IF lock_charge_exchange_rate('cccccccc-4444-0000-0000-000000000003', '2025-01-01') THEN
    RAISE EXCEPTION 'FAILED: missing exchange rate was silently locked';
  END IF;
  RAISE NOTICE 'ok: missing exchange rate remains NULL';
END $$;

SELECT lock_charge_exchange_rate('cccccccc-4444-0000-0000-000000000003', '2026-01-02');
INSERT INTO job_charges (id, org_id, job_id, charge_type_id, side, quantity, unit_amount, amount, currency, status)
SELECT 'cccccccc-aaaa-0000-0000-000000000008', 'cccccccc-0000-0000-0000-000000000003',
       'cccccccc-3333-0000-0000-000000000003', id, 'buy', 1, 1, 1, 'PKR', 'confirmed'
  FROM test_charge_type;

DO $$ BEGIN
  IF (SELECT exchange_rate_to_base FROM job_charges WHERE id = 'cccccccc-4444-0000-0000-000000000003') IS DISTINCT FROM 280.50
     OR (SELECT amount_base FROM job_charges WHERE id = 'cccccccc-4444-0000-0000-000000000003') IS DISTINCT FROM 14025.00
     OR (SELECT exchange_rate_to_base FROM job_charges WHERE id = 'cccccccc-aaaa-0000-0000-000000000008') IS DISTINCT FROM 1
     OR (SELECT amount_base FROM job_charges WHERE id = 'cccccccc-aaaa-0000-0000-000000000008') IS DISTINCT FROM 1.00 THEN
    RAISE EXCEPTION 'FAILED: charge FX locking or PKR identity rate is wrong';
  END IF;
  RAISE NOTICE 'ok: USD locks at 280.50 and PKR locks at 1';
END $$;

SELECT lock_charge_exchange_rate('cccccccc-4444-0000-0000-000000000005', '2026-01-02');
UPDATE job_charges SET status = 'void' WHERE id = 'cccccccc-4444-0000-0000-000000000007';
UPDATE job_charges SET unit_amount = 51, amount = 51, status = 'confirmed' WHERE id = 'cccccccc-4444-0000-0000-000000000003';

DO $$ BEGIN
  IF (SELECT sell_total_base FROM job_profit WHERE job_id = 'cccccccc-3333-0000-0000-000000000003') IS DISTINCT FROM 33050.00
     OR (SELECT buy_total_base FROM job_profit WHERE job_id = 'cccccccc-3333-0000-0000-000000000003') IS DISTINCT FROM 15306.50
     OR (SELECT profit_base FROM job_profit WHERE job_id = 'cccccccc-3333-0000-0000-000000000003') IS DISTINCT FROM 17743.50
     OR (SELECT charges_missing_rate FROM job_profit WHERE job_id = 'cccccccc-3333-0000-0000-000000000003') IS DISTINCT FROM 0
     OR (SELECT profit_incomplete FROM job_profit WHERE job_id = 'cccccccc-3333-0000-0000-000000000003') IS DISTINCT FROM false THEN
    RAISE EXCEPTION 'FAILED: job profit totals or void exclusion are wrong';
  END IF;
  RAISE NOTICE 'ok: mixed-currency profit and void exclusion are correct';
END $$;

INSERT INTO job_charges (org_id, job_id, charge_type_id, side, quantity, unit_amount, amount, currency)
SELECT 'cccccccc-0000-0000-0000-000000000003', 'cccccccc-3333-0000-0000-000000000004', id, 'buy', 1, 10, 10, 'USD'
  FROM test_charge_type;
UPDATE job_charges SET status = 'confirmed' WHERE job_id = 'cccccccc-3333-0000-0000-000000000004';
DO $$ BEGIN
  IF (SELECT charges_missing_rate FROM job_profit WHERE job_id = 'cccccccc-3333-0000-0000-000000000004') IS DISTINCT FROM 1
     OR (SELECT profit_incomplete FROM job_profit WHERE job_id = 'cccccccc-3333-0000-0000-000000000004') IS DISTINCT FROM true THEN
    RAISE EXCEPTION 'FAILED: missing rate did not mark profit incomplete';
  END IF;
  IF (SELECT count(*) FROM job_charge_revisions WHERE charge_id = 'cccccccc-4444-0000-0000-000000000003') < 3 THEN
    RAISE EXCEPTION 'FAILED: charge revision history is incomplete';
  END IF;
  RAISE NOTICE 'ok: missing rates flag incomplete profit and revisions are recorded';
END $$;
RESET app.org_id;
DROP TABLE test_charge_type;