DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1
    FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name = 'parties'
      AND column_name = 'notes'
  ) THEN
    RAISE EXCEPTION 'FAILED: parties.notes column does not exist';
  END IF;
  RAISE NOTICE 'ok: parties.notes column exists';
END $$;

SET ROLE app_user;
SELECT set_config('app.org_id', 'cccccccc-0000-0000-0000-000000000003', false);
SELECT set_config('app.user_id', 'cccccccc-1111-0000-0000-000000000003', false);
SET app.change_reason = '0009 parties notes checks';

DO $$
DECLARE
  v_party_id uuid;
BEGIN
  INSERT INTO parties (org_id, name, party_types, notes)
  VALUES (
    current_setting('app.org_id')::uuid,
    'Migration 0009 notes check',
    ARRAY['client'],
    'Notes written by app_user'
  )
  RETURNING id INTO v_party_id;

  IF (SELECT notes FROM parties WHERE id = v_party_id) IS DISTINCT FROM 'Notes written by app_user' THEN
    RAISE EXCEPTION 'FAILED: app_user could not read notes written to its own party';
  END IF;
  RAISE NOTICE 'ok: app_user inserted a party with notes in its own org';
END $$;

RESET app.change_reason;
RESET app.user_id;
RESET app.org_id;
RESET ROLE;
